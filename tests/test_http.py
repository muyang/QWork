import http.client
import json
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import App, Handler, main


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.app = App(Path(self.temp.name)/"http.db")
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.cookie = ""

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp.cleanup()

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection(*self.server.server_address, timeout=10)
        conn.request(method, path, json.dumps(body) if body is not None else None,
                     {"Content-Type":"application/json", "Cookie":self.cookie, **(headers or {})})
        response = conn.getresponse()
        result = response.read()
        cookie = response.getheader("Set-Cookie")
        if cookie:
            self.cookie = cookie.split(";",1)[0]
        content_type = response.getheader("Content-Type", "")
        status = response.status
        conn.close()
        return status, json.loads(result) if "application/json" in content_type else result

    def setup_owner(self):
        status, _ = self.request("POST", "/api/setup", {"name":"Owner", "email":"owner@example.com", "password":"test-password-123"})
        self.assertEqual(status, 200)

    def test_auth_required_and_cookie_logout(self):
        self.assertEqual(self.request("GET", "/api/state")[0], 401)
        self.setup_owner()
        self.assertEqual(self.request("GET", "/api/state")[1]["me"]["role"], "owner")
        self.assertEqual(self.request("POST", "/api/logout", {})[0], 200)
        self.assertEqual(self.request("GET", "/api/state")[0], 401)

    def test_secretary_to_connector_uses_web_profile_without_external_network(self):
        import studio, model_config
        self.setup_owner()
        app=self.server.app
        app.profile_path=Path(self.temp.name)/"secretary"/"settings.json"
        app.studio.profile=lambda: model_config.load(app.profile_path)
        state=self.request("GET","/api/state")[1]
        headers={"Origin":f"http://127.0.0.1:{self.server.server_port}","X-QWork-Member":state["me"]["id"]}
        def post(path,body):
            status, result=self.request("POST","/api/"+path,body,headers)
            self.assertEqual(status,200,result)
            return result
        def response(text):
            return {"choices":[{"message":{"content":text},"finish_reason":"stop"}],"usage":{"total_tokens":27}}
        with patch.dict("os.environ",{},clear=True), patch.object(studio.models,"_request") as transport:
            post("admin/models/deepseek",dict(action="save",key="offline-example",model="test-model",
                 base_url="https://api.deepseek.com/v1"))
            transport.side_effect=[response('[{"goal":"比较竞争产品","kind":"ai"}]'),response("合成的草稿")]
            item=post("secretary/plan",dict(day=state["secretary"]["today"],requestId="test-profile-plan",
                smart="deepseek",provider="deepseek",confirm=True,list="整理假想产品"))["items"][0]
            self.assertEqual(item["status"],"DRAFT")
            self.assertEqual(transport.call_count,1)
            post("secretary/approve",dict(id=item["id"],version=item["version"],confirm=True))
            self.assertTrue(app.dispatch.run_once())
            self.assertEqual(transport.call_count,2)
            for call in transport.call_args_list:
                self.assertEqual(call.args[:3],("deepseek","api.deepseek.com","/v1/chat/completions"))
                self.assertEqual(call.args[3]["model"],"test-model")
                self.assertNotIn("offline-example",str(call.args[3]))
            result=self.request("GET","/api/state")[1]
            job=result["studio"]["rooms"][0]["jobs"][0]
            self.assertEqual((job["status"],job["text"],job["agents"][0]["tokens"]),("REVIEW","合成的草稿",27))
            self.assertNotIn("offline-example",str(result))

    def test_adjacent_workspaces_have_independent_cookie_names(self):
        self.setup_owner()
        local, token = self.cookie.split("=", 1)
        self.assertEqual(local, f"qwork_session_{self.server.server_port}")
        sibling = f"qwork_session_{self.server.server_port+1}"
        self.cookie = sibling + "=" + token
        self.assertEqual(self.request("GET", "/api/state")[0], 401)
        self.cookie = local + "=" + token + "; " + sibling + "=other"
        self.assertEqual(self.request("GET", "/api/state")[0], 200)

    def test_duplicate_launch_cannot_interrupt_live_jobs(self):
        args = ["server.py", "--port", str(self.server.server_port)]
        with patch.object(sys, "argv", args), patch("server.App") as ctor:
            with self.assertRaises(OSError):
                main()
            ctor.assert_not_called()

    def test_mutation_and_persistence_over_http(self):
        self.setup_owner()
        status, project = self.request("POST", "/api/projects", {"title":"HTTP Project"})
        self.assertEqual(status, 201)
        status, task = self.request("POST", "/api/tasks", {"title":"HTTP Task", "project":project["id"]})
        self.assertEqual(status, 201)
        self.assertEqual(self.request("PATCH", "/api/tasks/"+task["id"], {"status":"done"})[0], 200)
        self.assertEqual(self.request("GET", "/api/state")[1]["tasks"][0]["status"], "done")

    def test_cross_origin_and_non_json_writes_rejected(self):
        self.setup_owner()
        self.assertEqual(self.request("POST", "/api/tasks", {"title":"bad"}, {"Origin":"https://attacker.example"})[0], 403)
        self.assertEqual(self.request("POST", "/api/tasks", {"title":"bad"}, {"Content-Type":"text/plain"})[0], 415)

    def test_member_cannot_invite_or_approve(self):
        self.setup_owner()
        self.request("POST", "/api/members", {"name":"Member", "email":"member@example.com", "password":"test-password-456"})
        _, approval = self.request("POST", "/api/approvals", {"title":"Budget", "amount":20})
        self.request("POST", "/api/logout", {})
        self.request("POST", "/api/login", {"email":"member@example.com", "password":"test-password-456"})
        self.assertEqual(self.request("POST", "/api/members", {"name":"Unauthorized"})[0], 403)
        self.assertEqual(self.request("POST", "/api/approvals/"+approval["id"]+"/decide", {"decision":"approved"})[0], 403)

    def test_whiteboard_http_roundtrip(self):
        self.setup_owner()
        _, board = self.request("POST", "/api/boards", {"title":"HTTP whiteboard"})
        path = "/api/boards/"+board["id"]+"/strokes"
        self.assertEqual(self.request("POST", path, {"id":"stroke1", "tool":"text", "color":"#6258e8", "points":[[30,50]], "text":"Shared idea"})[0], 200)
        self.assertEqual(self.request("GET", path)[1]["strokes"][0]["text"], "Shared idea")

    def test_only_explicit_assets_are_served(self):
        self.assertEqual(self.request("GET", "/office.js")[0], 200)
        self.assertEqual(self.request("GET", "/studio.js")[0], 200)
        self.assertEqual(self.request("GET", "/dispatch.js")[0], 200)
        self.assertEqual(self.request("GET", "/style.css")[0], 200)
        self.assertNotEqual(self.request("GET", "/../server.py")[0], 200)

    def test_studio_authorization_survives_cookie_switch(self):
        path = "/api/studio/rooms"
        self.assertEqual(self.request("POST", path, {"title":"anonymous"})[0], 401)
        self.setup_owner()
        owner = self.request("GET","/api/state")[1]["me"]["id"]
        creds = {"name":"Member", "email":"member@example.com", "password":"test-password-456"}
        self.assertEqual(self.request("POST", "/api/members", creds)[0], 201)
        _, private = self.request("POST", path, {"title":"private-sentinel"})
        _, team = self.request("POST", path, {"title":"team","scope":"team"})
        self.request("POST", "/api/logout", {})
        self.assertEqual(self.request("POST", "/api/login", creds)[0], 200)
        self.assertNotIn("private-sentinel", json.dumps(self.request("GET", "/api/state")[1]))
        self.assertEqual(self.request("POST", path+"/"+private["id"], {})[0], 404)
        note = {"mode":"note","version":team["updated"],"goal":"hello"}
        target = path+"/"+team["id"]
        self.assertEqual(self.request("POST", target, note, {"X-QWork-Member":owner})[0], 401)
        self.assertEqual(self.request("POST", target, note)[0], 200)
        self.assertEqual(self.request("POST", "/api/studio/models/demo", {"access":"admin","enabled":False})[0], 403)



    def test_company_api_profile_is_private_and_independent_from_host(self):
        import companies, model_config, studio
        root=self.server.app
        self.setup_owner()
        root.profile_path=Path(self.temp.name)/"local"/"settings.json"
        model_config.save({"QWORK_DEEPSEEK_KEY":"main-only"},root.profile_path)
        root.studio.profile=lambda: model_config.load(root.profile_path)
        origin={"Origin":f"http://127.0.0.1:{self.server.server_port}"}
        def api(path, data=None, headers=None, status=200):
            result, value=self.request("GET" if data is None else "POST","/api/"+path,data,headers)
            self.assertEqual(result,status,value)
            return value
        def create(name):
            cid=api("companies/create",{"name":name})["id"]
            headers={"X-QWork-Company":cid,**origin}
            state=api("state",headers=headers)
            headers["X-QWork-Member"]=state["me"]["id"]
            self.assertTrue(state["studio"]["canConfigure"])
            self.assertEqual(len(state["members"]),1)
            self.assertEqual(state["secretary"]["mode"],"A")
            self.assertFalse(state["talents"]["staff"])
            return headers, state
        with patch.dict("os.environ", {"QWORK_DEEPSEEK_KEY":"host-only","QWORK_DEEPSEEK_MODEL":"host-model",
                "QWORK_BAILIAN_KEY":"host-only","QWORK_CLAUDE_SSH":"host-ssh",
                "QWORK_QUOTE_API":"https://example.invalid","QWORK_ENABLE_QUOTE":"1"}, clear=True):
            h,state=create("Solo")
            other,_=create("Neighbour")
            self.assertFalse(state["studio"]["demo"])
            self.assertFalse(state["quote"]["enabled"] or state["quote"]["api"])
            self.assertFalse(any(m["configured"] and m["id"]!="demo" for m in state["studio"]["models"]))
            self.assertNotIn("host-model",json.dumps(state))
            self.assertFalse(api("admin/models/deepseek",headers=h)["saved"])
            api("admin/models/claude",headers=h,status=403)
            api("admin/models/codex",{"action":"save"},h,403)
            api("development",headers=h,status=403)
            api("runs",{"goal":"internal"},h,403)
            api("admin/models/deepseek",{"action":"save","model":"company-model","key":"company-key"},h)
            self.assertEqual(root.studio.profile(),{"QWORK_DEEPSEEK_KEY":"main-only"})
            self.assertFalse(api("admin/models/deepseek",headers=other)["saved"])
            result=api("state",headers=h)
            self.assertNotIn("company-key",json.dumps(result))
            self.assertEqual(next(m["access"] for m in result["studio"]["models"] if m["id"]=="deepseek"),"owner")
            self.assertNotIn("company-model",json.dumps(api("state",headers=other)))
            child=root._companies.apps[h["X-QWork-Company"]]
            seen=[]
            def synthetic(key,host,path,body):
                seen.append((studio.models._setting(key,"KEY"),body["model"]))
                return {"choices":[{"message":{"content":'[{"goal":"内部策划","kind":"ai"}]'}}]}
            with patch.object(studio.models,"_request",side_effect=synthetic):
                item=api("secretary/plan",{"requestId":"solo-2026-office","day":state["secretary"]["today"],
                    "smart":"deepseek","provider":"deepseek","confirm":True,"list":"合成任务"},h)["items"][0]
                api("secretary/approve",{"id":item["id"],"version":item["version"],"confirm":True},h)
                self.assertTrue(child.dispatch.run_once())
            self.assertEqual(seen,[("company-key","company-model")]*2)
            self.assertEqual(studio.models._setting("deepseek","KEY"),"host-only")
            self.assertFalse(studio.models.isolated())
            self.assertTrue(api("admin/models/deepseek",headers=h)["saved"])
            api("admin/models/deepseek",{"action":"clear"},h)
            self.assertFalse(api("admin/models/deepseek",headers=h)["saved"])
            self.assertFalse(next(m["configured"] for m in api("state",headers=h)["studio"]["models"] if m["id"]=="deepseek"))

    def test_owner_link_requires_local_consent_and_does_not_expose_the_source(self):
        import model_config, studio
        self.setup_owner()
        root=self.server.app
        root.profile_path=Path(self.temp.name)/"local"/"profile.json"
        data={"QWORK_DEEPSEEK_KEY":"private-dummy","QWORK_DEEPSEEK_MODEL":"linked-model",
              "QWORK_BAILIAN_KEY":"other-dummy"}
        model_config.save(data,root.profile_path)
        root.studio.profile=lambda: model_config.load(root.profile_path)
        main=self.request("GET","/api/state")[1]
        self.assertTrue(main["company"]["canLinkDeepSeek"])
        origin={"Origin":f"http://127.0.0.1:{self.server.server_port}"}
        body={"name":"Solo","useOwnerDeepSeek":True}
        for headers in (origin, {"X-QWork-Member":main["me"]["id"]}):
            self.assertEqual(self.request("POST","/api/companies/create",body,headers)[0],403)
        status,res=self.request("POST","/api/companies/create",body,{**origin,"X-QWork-Member":main["me"]["id"]})
        self.assertEqual(status,200,res)
        h={**origin,"X-QWork-Company":res["id"]}
        state=self.request("GET","/api/state",headers=h)[1]
        self.assertFalse(state["studio"]["canConfigure"] or state["company"]["canLinkDeepSeek"])
        self.assertTrue(state["studio"]["ownerDeepSeek"])
        self.assertNotIn("dummy",json.dumps(state))
        h["X-QWork-Member"]=state["me"]["id"]
        for channel in ("deepseek","bailian","claude"):
            for op in (None,"list","terminal","save","clear"):
                args=None if op is None else {"action":op}
                self.assertEqual(self.request("GET" if not op else "POST","/api/admin/models/"+channel,args,h)[0],403)
        app=root._companies.apps[res["id"]]
        replies=[{"text":'[{"goal":"内部策划","kind":"ai"}]',"tokens":1},{"text":"draft","tokens":1}]
        with patch.object(studio.models,"invoke",side_effect=replies) as invoke:
            plan=dict(day=state["secretary"]["today"],smart="deepseek",provider="deepseek",
                      confirm=True,list="合成任务",requestId="solo-owner-plan")
            status,value=self.request("POST","/api/secretary/plan",plan,h)
            self.assertEqual(status,200,value)
            item=value["items"][0]
            self.assertEqual(item["status"],"DRAFT")
            self.assertFalse(app.dispatch.run_once())
            self.assertEqual(self.request("POST","/api/secretary/approve",
                             dict(id=item["id"],version=item["version"],confirm=True),h)[0],200)
            self.assertTrue(app.dispatch.run_once())
            self.assertEqual(invoke.call_count,2)
        self.assertEqual(root.studio.profile(),data)
        self.assertFalse(app.profile_path.exists())

    def test_web_configuration(self):
        import model_config
        app = self.server.app
        self.setup_owner()
        state = self.request("GET","/api/state")[1]
        self.assertFalse(state["studio"]["canConfigure"])
        app.profile_path = Path(self.temp.name)/"local"/"settings.json"
        app.studio.profile = lambda: model_config.load(app.profile_path)
        headers={"Origin":f"http://127.0.0.1:{self.server.server_port}", "X-QWork-Member":state["me"]["id"]}
        url="/api/admin/models/deepseek"
        payload={"action":"save","key":"private-dummy","model":"test-model"}
        self.assertEqual(self.request("POST",url,payload)[0],403)
        self.assertEqual(self.request("POST",url,payload,headers)[0],200)
        self.assertEqual(self.request("POST",url,{**payload,"model":"changed","key":""},headers)[0],200)
        self.assertEqual(app.studio.profile()["QWORK_DEEPSEEK_KEY"],"private-dummy")
        for target in (url,"/api/state"):
            status,data = self.request("GET",target,headers=headers)
            self.assertEqual(status,200)
            self.assertNotIn("private-dummy",str(data))
            self.assertIn("changed",str(data))
        for bad in ({"key":"sk-sp-123"},{"model":"sk-dummy"},{"bin":"abc"}):
            self.assertEqual(self.request("POST",url,{**payload,**bad},headers)[0],400)
        self.assertEqual(self.request("POST",url,{"action":"clear"},headers)[0],200)
        self.assertEqual(app.studio.profile(),{})
        with patch("admin_models.aliases",return_value=["safe"]):
            for alias,code in (("unknown",400),("safe",200)):
                self.assertEqual(self.request("POST","/api/admin/models/claude",{"action":"save","ssh":alias},headers)[0],code)
        self.assertEqual(app.studio.profile()["QWORK_CLAUDE_USER"],state["me"]["id"])
        with patch("admin_models.Path.home",return_value=Path(self.temp.name)):
            folder = Path(self.temp.name)/".ssh"
            folder.mkdir()
            (folder/"known_hosts").write_text("demo ssh-ed25519 abc\n[remote]:2222 ssh-rsa abc\n|1|hidden ssh-rsa abc\n@revoked bad ssh-rsa abc\n")
            remote="/api/admin/models/claude"
            self.assertEqual(self.request("GET",remote,headers=headers)[1]["hosts"],["[demo]:22","[remote]:2222"])
            data={"action":"save","ssh":"[remote]:2222","login":"developer"}
            for bad in ({"ssh":"[unknown]:22"},{"login":"-x"},{"port":"100"}):
                self.assertEqual(self.request("POST",remote,{**data,**bad},headers)[0],400)
            self.assertEqual(self.request("POST",remote,data,headers)[0],200)
            self.assertEqual(app.studio.profile()["QWORK_CLAUDE_PORT"],"2222")
            self.assertEqual(self.request("GET",remote,headers=headers)[1]["ssh"],data["ssh"])
        with app.store.connect() as db:
            db.execute("UPDATE users SET role='admin'")
        self.assertEqual(self.request("POST",url,payload,headers)[0],403)
        self.assertEqual(self.request("GET",url,headers=headers)[0],403)


    def test_model_catalog_no_save_and_no_secret(self):
        import admin_models,model_config
        self.setup_owner()
        app=self.server.app
        app.profile_path=Path(self.temp.name)/"local"/"settings.json"
        user=self.request("GET","/api/state")[1]["me"]
        headers={"Origin":f"http://127.0.0.1:{self.server.server_port}","X-QWork-Member":user["id"]}
        url="/api/admin/models/bailian"
        settings=self.request("GET",url,headers=headers)[1]
        self.assertIn("qwen-plus",settings["presets"])
        payload={"action":"list","workspace":"","model":"","key":"dummy-key",
                 "base_url":"https://dashscope-intl.aliyuncs.com/compatible-mode/v1"}
        with patch.object(admin_models.models,"_request",return_value={"output":{"models":[{"model":"qwen-one"}]}}) as req:
            self.assertEqual(self.request("POST",url,payload,headers),(200,{"models":["qwen-one"]}))
            self.assertFalse(app.profile_path.exists())
            self.assertEqual(self.request("POST",url,{**payload,"action":"save","model":"qwen-one"},headers)[0],200)
            self.assertEqual(self.request("POST",url,{**payload,"key":""},headers)[0],200)
            self.assertEqual(self.request("POST",url,{**payload,"base_url":"https://untrusted.invalid"},headers)[0],400)
            self.assertEqual(req.call_count,2)
            self.assertNotIn("dummy-key",str(self.request("GET",url,headers=headers)))
            self.assertEqual(model_config.load(app.profile_path)["QWORK_BAILIAN_BASE_URL"],payload["base_url"])

    def test_launch_requires_bound_owner_host_and_confirmation(self):
        import admin_models, model_config, claude_terminal
        self.setup_owner()
        app=self.server.app
        app.profile_path=Path(self.temp.name)/"local"/"settings.json"
        user=self.request("GET","/api/state")[1]["me"]
        headers={"Origin":f"http://127.0.0.1:{self.server.server_port}","X-QWork-Member":user["id"]}
        url="/api/admin/models/claude"
        model_config.save({"QWORK_CLAUDE_SSH":"worker","QWORK_CLAUDE_LOGIN":"dev","QWORK_CLAUDE_MODE":"terminal",
                           "QWORK_CLAUDE_USER":user["id"]},app.profile_path)
        body={"action":"terminal","confirm":True,"target":"worker","login":"dev"}
        with patch.object(admin_models,"aliases",return_value=["worker"]),patch.object(claude_terminal,"launch",return_value={"opened":True}) as launch:
            for changes in ({"confirm":False},{"target":"other"},{"command":"echo x"},{"login":"someone"}):
                self.assertEqual(self.request("POST",url,{**body,**changes},headers)[0],403)
            self.assertEqual(self.request("POST",url,body,{**headers,"Origin":"https://example.com"})[0],403)
            launch.assert_not_called()
            self.assertEqual(self.request("POST",url,body,headers)[0],200)
            launch.assert_called_once()
            self.request("POST","/api/studio/models/claude",{"access":"personal","enabled":False})
            self.assertEqual(self.request("POST",url,body,headers)[0],403)
            launch.assert_called_once()
        with admin_models.models.using_config(model_config.load(app.profile_path)):
            cmd=claude_terminal.command()
            self.assertEqual(cmd[:2],["/usr/bin/ssh","-tt"])
            self.assertEqual(cmd[-2],"worker")
            self.assertIn("StrictHostKeyChecking=yes",cmd)
            self.assertNotIn("BatchMode=yes",cmd)
            self.assertNotIn("ANTHROPIC_API_KEY",cmd[-1])
            self.assertIn("exec claude",cmd[-1])

if __name__ == "__main__":
    unittest.main()
