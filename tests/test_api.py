import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

os.environ["SESSION_SECRET"] = "test-secret-long-enough-for-local-tests"
os.environ["ADMIN_USERNAME"] = "admin"
from argon2 import PasswordHasher
os.environ["ADMIN_PASSWORD_HASH"] = PasswordHasher().hash("correct-password")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient
from app.main import app
from app.database import get_db
from app.security import key_hash, _attempts


class Cursor:
    def __init__(self, one=None, all_=None): self.one, self.all_ = one, all_ or []
    async def fetchone(self): return self.one
    async def fetchall(self): return self.all_


class Conn:
    def __init__(self, db): self.db = db
    def transaction(self): return self.db.pool.connection()
    async def execute(self, sql, params=()):
        db = self.db
        if db.fail: raise RuntimeError("database offline")
        if "from public.devices where device_id=%s and api_key_hash=%s" in sql:
            device = db.devices.get(params[0]); return Cursor({"device_id":params[0], "is_active":device["is_active"]} if device and device["api_key_hash"]==params[1] else None)
        if "insert into public.logs" in sql:
            rows=params[0].obj; added=[]
            for row in rows:
                if row["event_id"] not in db.events: db.events.add(row["event_id"]); added.append({"id":len(db.events)})
            return Cursor(all_=added)
        if "insert into public.devices" in sql:
            device={"id":str(uuid4()),"device_id":params[0],"device_name":params[1],"device_mode":params[2],"firmware_version":params[3],"hardware_version":params[4],"api_key_hash":params[5],"is_active":True,"last_seen":None,"created_at":"now","updated_at":"now"}; db.devices[params[0]]=device
            return Cursor({k:v for k,v in device.items() if k!="api_key_hash"})
        if "update public.devices set api_key_hash=" in sql:
            device=db.devices.get(params[1]);
            if not device:return Cursor()
            device.update(api_key_hash=params[0],is_active=False);return Cursor({"device_id":params[1]})
        if "select * from public.logs" in sql: return Cursor(all_=[])
        if "select count(*) total from public.logs" in sql:return Cursor({"total":0})
        if "select count(*) total" in sql:return Cursor({"total":len(db.devices),"active":sum(x["is_active"] for x in db.devices.values())})
        if "count(*) filter" in sql:return Cursor({"today":0,"errors":0,"warnings":0})
        return Cursor()


class Pool:
    def __init__(self, db):self.db=db
    @asynccontextmanager
    async def connection(self): yield Conn(self.db)


class FakeDB:
    def __init__(self): self.devices={};self.events=set();self.fail=False;self.pool=Pool(self)
    async def ping(self):return not self.fail


def payload(**changes):
    p={"device_id":"WMS-001","device_mode":"palletiser","logs":[{"event_id":str(uuid4()),"timestamp":"2026-11-27T14:30:00+05:30","level":"INFO","tag":"RFID","message":"Detected","metadata":{}}]}
    p.update(changes);return p


def client_db():
    db=FakeDB();db.devices["WMS-001"]={"is_active":True,"api_key_hash":key_hash("test-device-key")}
    app.dependency_overrides[get_db]=lambda:db
    _attempts.clear()
    return TestClient(app),db


def admin(client):
    r=client.post('/api/v1/auth/login',json={"username":"admin","password":"correct-password"});assert r.status_code==200
    return {"X-CSRF-Token":r.json()["csrf_token"]}


def test_authentication_and_protected_route():
    c,_=client_db();assert c.get('/api/v1/devices').status_code==401
    assert c.post('/api/v1/auth/login',json={"username":"admin","password":"wrong"}).status_code==401
    headers=admin(c);assert c.get('/api/v1/auth/me').status_code==200
    assert c.post('/api/v1/auth/logout').status_code==403
    assert c.post('/api/v1/auth/logout',headers=headers).status_code==200
    assert c.get('/api/v1/auth/me').status_code==401


def test_ingestion_and_duplicates():
    c,db=client_db();headers={"Authorization":"Bearer test-device-key"};p=payload()
    first=c.post('/api/v1/logs/batch',json=p,headers=headers);assert first.status_code==200;assert first.json()["inserted"]==1
    second=c.post('/api/v1/logs/batch',json=p,headers=headers);assert second.status_code==200;assert second.json()["duplicates"]==1


def test_invalid_and_inactive_device():
    c,db=client_db();p=payload()
    assert c.post('/api/v1/logs/batch',json=p,headers={"Authorization":"Bearer bad"}).status_code==401
    db.devices["WMS-001"]["is_active"]=False
    assert c.post('/api/v1/logs/batch',json=p,headers={"Authorization":"Bearer test-device-key"}).status_code==403


def test_invalid_payloads():
    c,_=client_db();h={"Authorization":"Bearer test-device-key"}
    for change in ({"logs":[{**payload()["logs"][0],"level":"FATAL"}]},
                   {"logs":[{**payload()["logs"][0],"timestamp":"2026-11-27T14:30:00"}]},
                   {"logs":[{"message":"missing fields"}]}):
        assert c.post('/api/v1/logs/batch',json=payload(**change),headers=h).status_code==422
    assert c.post('/api/v1/logs/batch',content=b'x'*2_100_000,headers=h).status_code==413


def test_database_unavailable():
    c,db=client_db();db.fail=True
    assert c.post('/api/v1/logs/batch',json=payload(),headers={"Authorization":"Bearer test-device-key"}).status_code==503


def test_registration_and_revocation():
    c,db=client_db();h=admin(c)
    created=c.post('/api/v1/devices',headers=h,json={"device_id":"WMS-002","device_name":"Forklift 2","device_mode":"forklift"})
    assert created.status_code==201;key=created.json()["api_key"]
    assert db.devices["WMS-002"]["api_key_hash"]==key_hash(key)
    revoked=c.delete('/api/v1/devices/WMS-002/api-key',headers=h)
    assert revoked.status_code==200;assert not db.devices["WMS-002"]["is_active"]
    assert db.devices["WMS-002"]["api_key_hash"]!=key_hash(key)
