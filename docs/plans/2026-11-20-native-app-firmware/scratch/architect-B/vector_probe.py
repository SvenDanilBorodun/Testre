"""Probe: generate shared vectors from TODAY's Python driver (AST-extracted, deps-free) and
check that a C11 port of the tick guards + CRC-32 + COBS matches them bit for bit.

Usage: python3 vector_probe.py <repo_root> <scratch_dir>
"""
import ast
import json
import os
import random
import subprocess
import sys
import textwrap
import time
import zlib

repo, scratch = sys.argv[1], sys.argv[2]
docker = os.path.join(repo, 'robotis_ai_setup', 'docker', 'open_manipulator')
sys.path.insert(0, docker)
import feetech_bus as fb  # noqa: E402

for k in ('EDUBOTICS_FEETECH_JOINT_SIGNS', 'EDUBOTICS_FEETECH_EDGE_MARGIN_TICKS',
          'EDUBOTICS_FEETECH_TORQUE_ABORT_TICKS', 'EDUBOTICS_FEETECH_GOAL_EDGE_MARGIN_TICKS',
          'EDUBOTICS_FEETECH_BOOT_POS_TOL_TICKS'):
    os.environ.pop(k, None)

path = os.path.join(docker, 'feetech_arm_node.py')
src = open(path, encoding='utf-8').read()
tree = ast.parse(src)
ns = {'math': __import__('math'), 'os': os, 'fb': fb, 'TICKS_PER_REV': 4096, 'CENTER_TICK': 2048}
wanted_f = {'edge_parked_joints', 'wrong_way_joints', 'rad_to_tick', 'rad_to_command_tick',
            '_parse_signs', '_parse_edge_margin', '_parse_torque_abort_ticks', '_parse_goal_edge_margin',
            '_parse_boot_pos_tolerance'}
wanted_c = {'SERVO_IDS', 'TICKS_PER_REV', 'CENTER_TICK', 'RAD_PER_TICK', '_DEFAULT_SIGNS', 'JOINT_SIGNS',
            '_DEFAULT_BOOT_POSITION_TOLERANCE_TICKS', 'BOOT_POSITION_TOLERANCE_TICKS',
            '_DEFAULT_EDGE_REFUSE_MARGIN_TICKS', '_EDGE_MARGIN_MAX_TICKS', 'EDGE_REFUSE_MARGIN_TICKS',
            '_DEFAULT_TORQUE_ABORT_ERROR_TICKS', '_TORQUE_ABORT_MIN_TICKS', '_TORQUE_ABORT_MAX_TICKS',
            'TORQUE_ABORT_ERROR_TICKS', '_DEFAULT_GOAL_EDGE_MARGIN_TICKS', '_GOAL_EDGE_MARGIN_MAX_TICKS',
            'GOAL_EDGE_MARGIN_TICKS', 'JOINT_LIMITS_RAD'}
for node in tree.body:
    if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id in wanted_c for t in node.targets):
        exec(compile(ast.Module([node], []), path, 'exec'), ns)
    if isinstance(node, ast.FunctionDef) and node.name in wanted_f:
        exec(compile(textwrap.dedent(ast.get_source_segment(src, node)), path, 'exec'), ns)

t0 = time.perf_counter()
# 1. edge guard: every tick x margins {0, 1, 40, 2047}
edge = []
for m in (0, 1, 40, 2047):
    for tick in range(4096):
        edge.append([m, tick, bool(ns['edge_parked_joints']({1: tick}, margin=m))])
# 2. command clamp: every tick x margins {0, 1, 128, 130}
clamp = []
for m in (0, 1, 128, 130):
    for tick in range(4096):
        rad = (tick - 2048) * ns['RAD_PER_TICK']
        clamp.append([m, tick, ns['rad_to_command_tick'](rad, 1, margin=m)])
# 3. wrong way: all (goal, present) pairs on a 1/16 grid + edges, thresholds {2048, 401, 0}
ww = []
grid = sorted(set(list(range(0, 4096, 16)) + [0, 1, 2, 2046, 2047, 2048, 2049, 4093, 4094, 4095]))
for th in (2048, 401, 0):
    for g in grid:
        for p in grid:
            ww.append([th, g, p, bool(ns['wrong_way_joints']({1: g}, {1: p}, threshold=th))])
gen_s = time.perf_counter() - t0

# 4. CRC-32 + COBS on random frames
random.seed(1)
frames = [bytes(random.randrange(256) for _ in range(random.randrange(0, 300))) for _ in range(2000)]


def cobs_encode(data):
    out, idx, code = bytearray([0]), 0, 1
    for b in data:
        if b == 0:
            out[idx] = code
            idx = len(out)
            out.append(0)
            code = 1
        else:
            out.append(b)
            code += 1
            if code == 0xFF:
                out[idx] = code
                idx = len(out)
                out.append(0)
                code = 1
    out[idx] = code
    return bytes(out)


crc = [[f.hex(), zlib.crc32(f) & 0xFFFFFFFF, cobs_encode(f).hex()] for f in frames]
vec = {'edge': edge, 'clamp': clamp, 'wrong_way': ww, 'crc_cobs': crc}
vpath = os.path.join(scratch, 'vectors_probe.json')
json.dump(vec, open(vpath, 'w'))
print(f'vectors: edge={len(edge)} clamp={len(clamp)} wrong_way={len(ww)} crc_cobs={len(crc)}; '
      f'generated in {gen_s:.2f} s; file {os.path.getsize(vpath)//1024} KiB')

C = r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static int edge_parked(int tick, int m){ if(m<=0) return 0; int a=tick, b=4095-tick; int d=a<b?a:b; return d<m; }
static int cmd_clamp(int tick, int m){ if(m<=0) return tick; int hi=4095-m; if(tick>hi) tick=hi; if(tick<m) tick=m; return tick; }
static int wrong_way(int g, int p, int th){ if(th<=0) return 0; int e=g-p; int naive=e<0?-e:e; int wrapped=4096-naive; return naive>th && wrapped<naive; }
static uint32_t crc_tab[256];
static void crc_init(void){ for(uint32_t i=0;i<256;i++){ uint32_t c=i; for(int k=0;k<8;k++) c = (c&1)? 0xEDB88320u^(c>>1) : c>>1; crc_tab[i]=c; } }
static uint32_t crc32(const uint8_t*d,size_t n){ uint32_t c=0xFFFFFFFFu; for(size_t i=0;i<n;i++) c=crc_tab[(c^d[i])&0xFF]^(c>>8); return c^0xFFFFFFFFu; }
static size_t cobs(const uint8_t*in,size_t n,uint8_t*out){ size_t idx=0,o=1; uint8_t code=1; out[0]=0;
  for(size_t i=0;i<n;i++){ if(in[i]==0){ out[idx]=code; idx=o++; out[idx]=0; code=1; } else { out[o++]=in[i]; code++; if(code==0xFF){ out[idx]=code; idx=o++; out[idx]=0; code=1; } } }
  out[idx]=code; return o; }
static int hexval(char c){ return c<='9'? c-'0' : (c|32)-'a'+10; }
int main(int argc,char**argv){ crc_init(); FILE*f=fopen(argv[1],"r"); char line[8192]; long bad=0,n=0;
  while(fgets(line,sizeof line,f)){ char kind[8]; int a,b,c,d;
    if(sscanf(line,"E %d %d %d",&a,&b,&c)==3){ n++; bad += edge_parked(b,a)!=c; }
    else if(sscanf(line,"C %d %d %d",&a,&b,&c)==3){ n++; bad += cmd_clamp(b,a)!=c; }
    else if(sscanf(line,"W %d %d %d %d",&a,&b,&c,&d)==4){ n++; bad += wrong_way(b,c,a)!=d; }
    else if(line[0]=='R'){ char hx[1024], cb[1200]; unsigned long want; hx[0]=0; cb[0]=0;
      char*p=line+2; char*s1=strchr(p,' '); *s1=0; strcpy(hx,p); p=s1+1; char*s2=strchr(p,' '); *s2=0; want=strtoul(p,0,10); p=s2+1; p[strcspn(p,"\n")]=0; strcpy(cb,p);
      size_t len=strlen(hx)/2; uint8_t buf[600], enc[700]; for(size_t i=0;i<len;i++) buf[i]=hexval(hx[2*i])*16+hexval(hx[2*i+1]);
      n++; if(crc32(buf,len)!=(uint32_t)want) bad++; size_t el=cobs(buf,len,enc); char eh[1500]; for(size_t i=0;i<el;i++) sprintf(eh+2*i,"%02x",enc[i]); eh[2*el]=0; if(strcmp(eh,cb)) bad++; }
  }
  printf("C runner: %ld cases, %ld mismatches\n", n, bad); return bad?1:0; }
'''
cpath = os.path.join(scratch, 'vector_probe.c')
open(cpath, 'w').write(C)
txt = os.path.join(scratch, 'vectors_probe.txt')
with open(txt, 'w') as fh:
    for m, t, v in edge:
        fh.write(f'E {m} {t} {int(v)}\n')
    for m, t, v in clamp:
        fh.write(f'C {m} {t} {v}\n')
    for th, g, p, v in ww:
        fh.write(f'W {th} {g} {p} {int(v)}\n')
    for h, c, e in crc:
        fh.write(f'R {h or "-"} {c} {e}\n'.replace('R - ', 'R  ') if not h else f'R {h} {c} {e}\n')
exe = os.path.join(scratch, 'vector_probe_bin')
subprocess.run(['cc', '-std=c11', '-O2', '-Wall', '-Wextra', '-fsanitize=address,undefined', cpath, '-o', exe], check=True)
r = subprocess.run([exe, txt], capture_output=True, text=True)
print(r.stdout.strip(), 'exit', r.returncode)
