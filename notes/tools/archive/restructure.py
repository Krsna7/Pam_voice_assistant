"""ONE-TIME SCRIPT, kept as history. Do not rerun: it appends to or rewrites pages that have since been edited by hand,
and it points at paths from a scratch folder. See notes/tools/README.md.
To run anyway: python3 this_file.py --force (and expect duplicates)."""
import sys
if "--force" not in sys.argv:
    raise SystemExit("archived one-time script; see notes/tools/README.md")
import os, re, shutil
ROOT="/Users/krishnan/Downloads/voice-agent"
N=ROOT+"/notes"
MOVE={
 "BUSINESS_NEEDS.md":"01-business/BUSINESS_NEEDS.md",
 "PORTFOLIO_AND_AGENCY_PLAN.md":"01-business/PORTFOLIO_AND_AGENCY_PLAN.md",
 "FEATURES.md":"02-product/FEATURES.md",
 "INDUSTRY_CATALOG.md":"02-product/INDUSTRY_CATALOG.md",
 "BUILD_PLAN.md":"03-plan/BUILD_PLAN.md",
 "PROGRESS.md":"03-plan/PROGRESS.md",
 "ARCHITECTURE.md":"04-design/ARCHITECTURE.md",
 "PROFILES.md":"04-design/PROFILES.md",
 "decisions":"04-design/decisions",
 "RUNBOOK.md":"05-operations/RUNBOOK.md",
 "E2E_TEST_PLAN.md":"06-testing/E2E_TEST_PLAN.md",
 "CONVERSATION_SCENARIOS.md":"06-testing/CONVERSATION_SCENARIOS.md",
 "REUSE_MAP.md":"07-research/REUSE_MAP.md",
 "OPEN_SOURCE_LANDSCAPE.md":"07-research/OPEN_SOURCE_LANDSCAPE.md",
}
# old absolute path -> new absolute path (files)
old_files=[]
for r,_,fs in os.walk(N):
    for f in fs:
        if f.endswith(".md"): old_files.append(os.path.join(r,f))
def newpath(old):
    rel=os.path.relpath(old,N)
    for k,v in MOVE.items():
        if rel==k or rel.startswith(k+"/"):
            return os.path.join(N,v+rel[len(k):])
    return old
mapping={o:newpath(o) for o in old_files}
# 1. rewrite relative links using old location, write to new location
LINK=re.compile(r"\]\(([^)\s]+)\)")
def fix_links(text, old, new):
    def rep(m):
        t=m.group(1)
        if re.match(r"^(https?:|mailto:|#)",t): return m.group(0)
        path,frag=(t.split("#",1)+[""])[:2] if "#" in t else (t,"")
        absold=os.path.normpath(os.path.join(os.path.dirname(old),path))
        if absold in mapping: target=mapping[absold]
        elif os.path.isdir(absold) and os.path.relpath(absold,N) in MOVE: target=os.path.join(N,MOVE[os.path.relpath(absold,N)])
        else: target=absold
        r=os.path.relpath(target,os.path.dirname(new))
        if path.endswith("/") and not r.endswith("/"): r+="/"
        return "]("+r+("#"+frag if frag else "")+")"
    return LINK.sub(rep,text)
contents={}
for o,n in mapping.items():
    contents[n]=fix_links(open(o).read(),o,n)
# 2. backtick refs `notes/NAME.md`, `notes/decisions/..`, in all text files
def fix_refs(text):
    for k,v in sorted(MOVE.items(),key=lambda kv:-len(kv[0])):
        text=re.sub(r"(?<![\w/.-])notes/"+re.escape(k),"notes/"+v,text)
    return text
# write files
for o in old_files: os.remove(o)
for n,t in contents.items():
    os.makedirs(os.path.dirname(n),exist_ok=True)
    open(n,"w").write(fix_refs(t))
# remove empty old dirs
for d in ("decisions",):
    p=os.path.join(N,d)
    if os.path.isdir(p) and not os.listdir(p): os.rmdir(p)
# 3. other files in repo
others=[ROOT+"/README.md",ROOT+"/CLAUDE.md",ROOT+"/TODO.md"]
for r,_,fs in os.walk(ROOT+"/.claude"):
    others+= [os.path.join(r,f) for f in fs if f.endswith(".md")]
for r,_,fs in os.walk(ROOT):
    if "/.git" in r or "/notes" in r or "venv" in r: continue
for p in others:
    if os.path.exists(p):
        s=open(p).read(); s2=fix_refs(s)
        # README links like (notes/FEATURES.md)
        if s2!=s: open(p,"w").write(s2)
print(len(mapping),"files moved")
