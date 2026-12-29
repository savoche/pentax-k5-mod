"""Small Fujitsu FR emulator on pypcode's p-code, for testing patches against the real firmware code.

    e = Emu(open('k5_dec.bin', 'rb').read())
    e.R('r8', 0xC0100000); e.wr(0xC0100336, 2, 3)      # registers; memory as (address, size, value), big-endian
    e.run(0x10358704, stop={0x10358754})               # until one of these addresses is reached
    e.R('r0'); e.trace                                 # results; every address executed

Reads outside the image and the memory you wrote raise KeyError, so a stray pointer shows up at once. No interrupts,
no peripherals, no kernel: put functions you don't want to run into `stop` and set the return value yourself.
Needs pypcode with the FR processor files; see research/README.md."""
import pypcode, struct
from pypcode import OpCode as O
L=next((l for a in pypcode.Arch.enumerate() for l in a.languages if l.id=='Fujitsu:BE:32:FR8n'),None)
if L is None: raise ImportError('the FR processor files are not installed in pypcode: see research/README.md')
CTX=pypcode.Context(L)
REG={k.lower():(v.offset,v.size) for k,v in CTX.registers.items()}
class Emu:
    def __init__(s, img, base=0x10000000):
        s.img=img; s.base=base; s.mem={}; s.reg={}; s.uniq={}; s.cache={}; s.trace=[]
    # memory
    def rb(s,a):
        a&=0xffffffff
        if a in s.mem: return s.mem[a]
        o=a-s.base
        if 0<=o<len(s.img): return s.img[o]
        raise KeyError(f'read unmapped {a:#x}')
    def rd(s,a,n): return int.from_bytes(bytes(s.rb(a+i) for i in range(n)),'big')
    def wr(s,a,n,v):
        for i,b in enumerate((v&((1<<(8*n))-1)).to_bytes(n,'big')): s.mem[(a+i)&0xffffffff]=b
    def _get(s,vn):
        sp=vn.space.name
        if sp=='const': return vn.offset
        if sp=='register':
            # assemble from byte-wise register store
            return int.from_bytes(bytes(s.reg.get(('b',vn.offset+i),0) for i in range(vn.size)),'big')
        if sp=='unique':   # byte-wise like registers (sub-varnodes such as unique[x+4:4] of an 8-byte product)
            return int.from_bytes(bytes(s.uniq.get(vn.offset+i,0) for i in range(vn.size)),'big')
        if sp=='ram': return s.rd(vn.offset,vn.size)
        raise ValueError(sp)
    def _set(s,vn,v):
        v&=(1<<(8*vn.size))-1
        sp=vn.space.name
        if sp=='register':
            for i,b in enumerate(v.to_bytes(vn.size,'big')): s.reg[('b',vn.offset+i)]=b
        elif sp=='unique':
            for i,b in enumerate(v.to_bytes(vn.size,'big')): s.uniq[vn.offset+i]=b
        elif sp=='ram': s.wr(vn.offset,vn.size,v)
        else: raise ValueError(sp)
    def R(s,name,v=None):
        o,n=REG[name]
        class V: pass
        vn=V(); vn.space=V(); vn.space.name='register'; vn.offset=o; vn.size=n
        if v is None: return s._get(vn)
        s._set(vn,v)
    def step(s,pc):
        op0 = s.rb(pc)
        if op0 in (0x8C, 0x8D):          # LDM0 / LDM1: the SLEIGH spec lifts them as stores (bug) - done by hand
            mask = s.rb(pc + 1); base = 0 if op0 == 0x8C else 8
            sp = s.R('r15')
            for i in range(8):                      # LDM0: bit i -> r(i); LDM1: bit i -> r(8+i); ascending
                if mask >> i & 1:
                    s.R(f'r{base + i}', s.rd(sp, 4)); sp += 4
            if not (base == 8 and mask >> 7 & 1): s.R('r15', sp)
            s.trace.append(pc)
            return pc + 2
        # LSL Rj,Ri: the SLEIGH spec uses only 4 bits of Rj, the CPU 5. Run it as LSL #n,Ri, also in a delay slot.
        delayed = op0 >= 0xF0 or 0xD8 <= op0 <= 0xDF or op0 == 0x9F and s.rb(pc + 1) >> 4 < 3
        k = 2 if delayed else 0; fix = None
        if s.rb(pc + k) == 0xB6:
            x = s.rb(pc + k + 1); n = s.R(f'r{x >> 4}') & 31; fix = bytes([0xB4 + (n >> 4), (n & 15) << 4 | x & 15])
        if (pc, fix) not in s.cache:
            buf=bytes(s.rb(pc+i) for i in range(16))
            if fix: buf = buf[:k] + fix + buf[k + 2:]
            t=CTX.translate(buf,pc,0,0,1)
            s.cache[pc, fix]=t
        t=s.cache[pc, fix]
        ops=t.ops; ins_len=sum(i.length for i in [t.instructions[0]]) if hasattr(t,'instructions') else None
        nxt=None; i=0; start=pc
        # find instruction length incl. delay slot from IMARK ops
        imarks=[op for op in ops if op.opcode==O.IMARK]
        end=max(vn.offset+vn.size for op in imarks for vn in op.inputs)
        s.trace.append(pc)
        while i<len(ops):
            op=ops[i]; oc=op.opcode; inp=op.inputs; out=op.output
            g=lambda k: s._get(inp[k])
            if oc==O.IMARK: i+=1; continue
            if oc in (O.BRANCH,O.CALL):
                if inp[0].space.name=='const': i+=inp[0].offset; continue
                return inp[0].offset
            if oc==O.CBRANCH:
                if g(1):
                    if inp[0].space.name=='const': i+=inp[0].offset; continue
                    return inp[0].offset
                i+=1; continue
            if oc in (O.BRANCHIND,O.CALLIND,O.RETURN): return g(0)
            sz=out.size if out else 0; m=(1<<(8*sz))-1 if sz else 0
            def sx(v,n): return v-(1<<(8*n)) if v>>(8*n-1) else v
            if oc==O.COPY: v=g(0)
            elif oc==O.LOAD: v=s.rd(g(1),sz)
            elif oc==O.STORE: s.wr(g(1),inp[2].size,g(2)); i+=1; continue
            elif oc==O.INT_ADD: v=g(0)+g(1)
            elif oc==O.INT_SUB: v=g(0)-g(1)
            elif oc==O.INT_MULT: v=g(0)*g(1)
            elif oc==O.INT_AND: v=g(0)&g(1)
            elif oc==O.INT_OR: v=g(0)|g(1)
            elif oc==O.INT_XOR: v=g(0)^g(1)
            elif oc==O.INT_NEGATE: v=~g(0)
            elif oc==O.INT_2COMP: v=-g(0)
            elif oc==O.INT_ZEXT: v=g(0)
            elif oc==O.INT_SEXT: v=sx(g(0),inp[0].size)
            elif oc==O.INT_LEFT: v=g(0)<<g(1) if g(1)<64 else 0
            elif oc==O.INT_RIGHT: v=g(0)>>g(1)
            elif oc==O.INT_SRIGHT: v=sx(g(0),inp[0].size)>>min(g(1),63)
            elif oc==O.INT_EQUAL: v=int(g(0)==g(1))
            elif oc==O.INT_NOTEQUAL: v=int(g(0)!=g(1))
            elif oc==O.INT_LESS: v=int(g(0)<g(1))
            elif oc==O.INT_LESSEQUAL: v=int(g(0)<=g(1))
            elif oc==O.INT_SLESS: v=int(sx(g(0),inp[0].size)<sx(g(1),inp[1].size))
            elif oc==O.INT_SLESSEQUAL: v=int(sx(g(0),inp[0].size)<=sx(g(1),inp[1].size))
            elif oc==O.INT_CARRY: v=int(g(0)+g(1)>=(1<<(8*inp[0].size)))
            elif oc==O.INT_SCARRY:
                n=inp[0].size; r=sx(g(0),n)+sx(g(1),n); v=int(not(-(1<<(8*n-1))<=r<(1<<(8*n-1))))
            elif oc==O.INT_SBORROW:
                n=inp[0].size; r=sx(g(0),n)-sx(g(1),n); v=int(not(-(1<<(8*n-1))<=r<(1<<(8*n-1))))
            elif oc==O.BOOL_NEGATE: v=int(not g(0))
            elif oc==O.BOOL_AND: v=int(bool(g(0)) and bool(g(1)))
            elif oc==O.BOOL_OR: v=int(bool(g(0)) or bool(g(1)))
            elif oc==O.BOOL_XOR: v=int(bool(g(0))!=bool(g(1)))
            elif oc==O.POPCOUNT: v=bin(g(0)).count('1')
            elif oc==O.SUBPIECE: v=g(0)>>(8*g(1))
            elif oc==O.INT_DIV: v=g(0)//g(1)
            elif oc==O.INT_REM: v=g(0)%g(1)
            elif oc in (O.INT_SDIV,O.INT_SREM):
                a,b=sx(g(0),inp[0].size),sx(g(1),inp[1].size); q=abs(a)//abs(b); q=-q if (a<0)!=(b<0) else q
                v=q if oc==O.INT_SDIV else a-q*b
            else: raise NotImplementedError(f'{oc} at {pc:#x}')
            s._set(out,v); i+=1
        return end
    def run(s,pc,stop,maxn=10000):
        for _ in range(maxn):
            if pc in stop: return pc
            pc=s.step(pc)
        raise RuntimeError('no stop')
