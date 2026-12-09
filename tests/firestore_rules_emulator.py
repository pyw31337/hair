import json, os, sys, base64, hashlib, urllib.request, urllib.error
TOKDIR=os.environ.get('TOKDIR','/workspace/audit/hair-sec')
P='demo-letshair'; MODE=sys.argv[1]
FS='http://127.0.0.1:8080'; AU='http://127.0.0.1:9099'
DB=f'projects/{P}/databases/(default)/documents'
def req(method, url, body=None, tok=None):
    h={'content-type':'application/json'}
    if tok: h['authorization']='Bearer '+tok
    r=urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, headers=h, method=method)
    try:
        with urllib.request.urlopen(r) as x: return x.status, json.loads(x.read() or b'{}')
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or b'{}')
def sv(v):
    if isinstance(v,str): return {'stringValue':v}
    if isinstance(v,bool): return {'booleanValue':v}
    if isinstance(v,int): return {'integerValue':str(v)}
def doc(d): return {k:sv(v) for k,v in d.items()}
def commit(writes, tok=None): return req('POST', f'{FS}/v1/{DB}:commit', {'writes':writes}, tok)[0]
def upd(path, fields, mask, ts=None):
    w={'update':{'name':f'{DB}/{path}','fields':doc(fields)},'updateMask':{'fieldPaths':mask},'currentDocument':{'exists':True}}
    if ts: w['updateTransforms']=[{'fieldPath':ts,'setToServerValue':'REQUEST_TIME'}]
    return w
def create(path, fields, ts='createdAt'):
    return {'update':{'name':f'{DB}/{path}','fields':doc(fields)},'currentDocument':{'exists':False},'updateTransforms':[{'fieldPath':ts,'setToServerValue':'REQUEST_TIME'}]}
def cancel_hash(rid,last4):  # same as app: std base64 then +/ -> -_ (padding kept)
    return base64.b64encode(hashlib.sha256(f'{rid}:{last4}'.encode()).digest()).decode().replace('+','-').replace('/','_')
OWNER='owner'
# seed as owner (bypasses rules)
commit([{'update':{'name':f'{DB}/hairShops/jhair','fields':doc({'id':'jhair','name':'T'})}},
        {'update':{'name':f'{DB}/hairShops/jhair/private/admin','fields':doc({'pwHash':'x','salt':'y','algo':'a'})}}], OWNER)
res=[]
def check(name, got, want): res.append((name, got, want, got==want)); print(('PASS' if got==want else 'FAIL'), name, got, 'want', want)
g=lambda p,t=None: req('GET', f'{FS}/v1/{DB}/{p}', tok=t)[0]
check('anon get shop', g('hairShops/jhair'), 200)
check('anon get private/admin', g('hairShops/jhair/private/admin'), 200 if MODE=='interim' else 403)
check('anon list private', g('hairShops/jhair/private'), 403)
check('anon list slots', g('hairShops/jhair/slots'), 200)
rid='ZZTEST0001'; last4='4321'
base={'style':'커트','reserve_date':'2099-12-31','reserve_time':15,'trash':0}
w=[create(f'hairShops/jhair/reservations/{rid}', {**base,'name':'테스트','tel':'010-0000-4321','comment':'-','cancelHash':cancel_hash(rid,last4),'createdDate':'2026-12-09'}),
   create(f'hairShops/jhair/slots/{rid}', {**base,'name':'테'})]
check('anon booking batch (reservation+slot)', commit(w), 200)
check('anon get reservation (PII)', g(f'hairShops/jhair/reservations/{rid}'), 403)
check('anon list reservations (PII)', g('hairShops/jhair/reservations'), 403)
check('anon slot without reservation', commit([create('hairShops/jhair/slots/ORPHAN1', {**base,'name':'x'})]), 403)
check('anon slot full name leak', commit([create('hairShops/jhair/reservations/R2', {**base,'name':'홍길동','tel':'1','cancelHash':'h'}), create('hairShops/jhair/slots/R2', {**base,'name':'홍길동'})]), 403)
cw=lambda pin: [upd(f'hairShops/jhair/reservations/{rid}', {'trash':1,'cancelProof':pin}, ['trash','cancelProof'], 'cancelledAt'), upd(f'hairShops/jhair/slots/{rid}', {'trash':1}, ['trash'], 'cancelledAt')]
check('anon cancel wrong last4', commit(cw('0000')), 403)
check('anon cancel right last4', commit(cw(last4)), 200)
check('anon update shop doc', commit([upd('hairShops/jhair', {'name':'hack'}, ['name'])]), 403)
check('anon overwrite private/admin', commit([{'update':{'name':f'{DB}/hairShops/jhair/private/admin','fields':doc({'pwHash':'evil','salt':'s'})}}]), 403)
check('anon create shop with adminPw', commit([{'update':{'name':f'{DB}/hairShops/newshop','fields':doc({'adminPw':'p'})},'currentDocument':{'exists':False}}]), 403)
# auth: real emulator sign-up (same as app's createUserWithEmailAndPassword)
def signup(email): return req('POST', f'{AU}/identitytoolkit.googleapis.com/v1/accounts:signUp?key=fake', {'email':email,'password':'pw123456','returnSecureToken':True})[1]['idToken']
if MODE != 'uid':
  adm=signup('jhair-admin@letshair.app'); other=signup('someone@letshair.app')
  check('admin list reservations', g('hairShops/jhair/reservations', adm), 200)
  check('admin update shop', commit([upd('hairShops/jhair', {'name':'T2'}, ['name'])], adm), 200)
  check('admin write holiday', commit([{'update':{'name':f'{DB}/hairShops/jhair/holidays/custom-2099-12-30','fields':doc({'date':'2099-12-30'})}}], adm), 200)
  check('other user list reservations', g('hairShops/jhair/reservations', other), 403)
print('SUMMARY', MODE, sum(r[3] for r in res), '/', len(res))

if MODE == 'uid':
    ta=open(f'{TOKDIR}/tok_admin.txt').read(); th=open(f'{TOKDIR}/tok_hijack.txt').read(); to=open(f'{TOKDIR}/tok_other.txt').read()
    u=[]
    def ck(n,got,want): u.append(got==want); print('PASS' if got==want else 'FAIL', n, got,'want',want)
    ck('pinned-uid admin list reservations', g('hairShops/jhair/reservations', ta), 200)
    ck('pinned-uid admin get private/admin', g('hairShops/jhair/private/admin', ta), 403)
    ck('pinned-uid admin update shop', commit([upd('hairShops/jhair', {'name':'T3'}, ['name'])], ta), 200)
    ck('pinned-uid admin write holiday', commit([{'update':{'name':f'{DB}/hairShops/jhair/holidays/custom-2099-12-29','fields':doc({'date':'2099-12-29'})}}], ta), 200)
    ck('same email, different uid (hijack) list reservations', g('hairShops/jhair/reservations', th), 403)
    ck('same email, different uid (hijack) update shop', commit([upd('hairShops/jhair', {'name':'evil'}, ['name'])], th), 403)
    ck('same email, different uid (hijack) overwrite private/admin', commit([{'update':{'name':f'{DB}/hairShops/jhair/private/admin','fields':doc({'pwHash':'evil'})}}], th), 403)
    ck('other user list reservations', g('hairShops/jhair/reservations', to), 403)
    ck('anon create new shop doc', commit([{'update':{'name':f'{DB}/hairShops/newshop','fields':doc({'name':'n'})},'currentDocument':{'exists':False}}]), 403)
    ck('anon create private doc', commit([{'update':{'name':f'{DB}/hairShops/jhair/private/other','fields':doc({'x':'1'})},'currentDocument':{'exists':False}}]), 403)
    ck('admin delete shop doc', commit([{'delete':f'{DB}/hairShops/jhair'}], ta), 403)
    print('SUMMARY uid', sum(u),'/',len(u))
    sys.exit(0 if all(u) else 1)
if MODE != 'uid':
    sys.exit(0 if all(r[3] for r in res) else 1)
