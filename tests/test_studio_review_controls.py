"""Run the shipped Studio review logic against controlled DOM and media doubles."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

DASHBOARD = Path(__file__).resolve().parents[1] / "assets" / "twitch_auto.html"


@unittest.skipUnless(shutil.which("node"), "Node.js is required to exercise Studio JavaScript")
class StudioReviewControlsTests(unittest.TestCase):
    def test_seek_review_and_scan_states(self) -> None:
        app = re.search(r"<script>(.*?)</script>", DASHBOARD.read_text(encoding="utf-8"), re.S)
        self.assertIsNotNone(app)
        script, _, _ = app[1].rpartition("\ninitWorkspaceNavigation();")
        self.assertTrue(script, "Expected one explicit dashboard start call")
        tests = r"""
        const vm=require('node:vm'), assert=require('node:assert/strict');
        const attrs={};
        const elements=new Map();
        const el=id=>{
          if(!elements.has(id)){
            elements.set(id,{id,textContent:"",value:"",hidden:false,disabled:false,
              dataset:{},querySelectorAll:()=>[],setAttribute:(key,value)=>{attrs[key]=value},
              addEventListener(){},removeEventListener(){},
              classList:{toggle(){},add(){},remove(){}}});
          }
          return elements.get(id);
        };
        const document={getElementById:el,body:{dataset:{workspaceView:"studio"}},
          addEventListener(){},querySelectorAll:()=>[]};
        const calls=[];let rejectFeedback=false;
        const fetch=async(url)=>{
          calls.push(url);
          if(url==="/api/learning/feedback"){
            return rejectFeedback?{ok:false,json:async()=>({error:"Test error"})}:
              {ok:true,json:async()=>({feedback_count:1,adjustment:.02})};
          }
          throw Error("Unexpected request: "+url);
        };
        const window={addEventListener(){}};
        const box=vm.createContext({assert,document,window,fetch,console});
        box.advanceLog=[];box.toasts=[];
        vm.runInContext(APP,box);
        vm.runInContext(`
          showToast=(message)=>toasts.push(message);
          loadLearning=async()=>{};
          advanceReview=()=>advanceLog.push(selectedOutputId);
          const player=el("studioPlayer");
          Object.assign(player,{duration:20,currentTime:0,paused:true,error:null});
          selectedOutputId="clip";
          outputRecords.set("clip",{style_tags:["reaction"]});

          assert.equal(studioSwipeThreshold(400),88);
          assert.equal(studioSwipeDirection(30,2,88),null);
          assert.equal(studioSwipeDirection(100,98,88),null);
          assert.equal(studioSwipeDirection(-104,4,88),"reject");
          assert.equal(studioSwipeDirection(104,4,88),"keep");
          seekStudio(8.5);
          assert.equal(player.currentTime,8.5);
          assert.equal(el("studioSeek").max,"20");
          assert.equal(el("studioSeek").value,"8.5");
          seekStudio(256);
          assert.equal(player.currentTime,20);
          seekStudio(-8);
          assert.equal(player.currentTime,0);
          seekStudio("not a number");
          assert.equal(player.currentTime,0);

          studioScanState={status:"idle",auto_scan_enabled:false};
          updateStudioScanSummary();
          assert.equal(el("studioScanState").textContent,"Manual scan mode");
          studioScanState={status:"complete",found:4,processed:0,auto_scan_enabled:true};
          updateStudioScanSummary();
          assert.equal(el("studioScanState").textContent,"Scheduled scans enabled");
          assert.match(el("studioEmptyMessage").textContent,/4 found.*no edits/);

          document.body.dataset.workspaceView="learn";
          handleClipReviewKeys({key:"ArrowRight",preventDefault:()=>{throw Error("Hotkey was captured elsewhere")}});
          document.body.dataset.workspaceView="studio";
          el("soeConfirmDialog").open=true;
          handleClipReviewKeys({key:"Delete",preventDefault:()=>{throw Error("Hotkey was captured inside confirmation")}});
        `,box);
        assert.deepEqual(calls,[]);
        (async()=>{
          const feedback=()=>vm.runInContext('clipFeedback("reject",encodeURIComponent("[]"),"clip")',box);
          rejectFeedback=true;
          await feedback();
          assert.match(el("studioReviewStatus").textContent,/Could not save feedback: Test error/);
          assert.deepEqual(box.advanceLog,[]);
          rejectFeedback=false;
          await feedback();
          assert.match(el("studioReviewStatus").textContent,/Saved reject feedback/);
          assert.equal(box.toasts.at(-1),"Saved reject feedback.");
          assert.deepEqual(box.advanceLog,[]);
          vm.runInContext('outputRecords.set("next",{style_tags:["reaction"]});',box);
          await feedback();
          assert.match(box.toasts.at(-1),/moving to the next clip/);
          assert.deepEqual(box.advanceLog,["clip"]);
          const replies=[];
          box.fetch=(url)=>{assert.equal(url,"/api/status");return new Promise(resolve=>replies.push(resolve));};
          vm.runInContext('renderAutomation=()=>{}; loadClips=async()=>{}; loadOutputs=async()=>{};',box);
          const first=vm.runInContext('refreshStatus()',box),second=vm.runInContext('refreshStatus()',box);
          const state=message=>({ok:true,json:async()=>({state:{status:"searching",message}})});
          replies[1](state("YouTube query 4/5"));await second;
          replies[0](state("YouTube query 1/5"));await first;
          assert.match(el("status").textContent,/YouTube query 4\/5/);
          assert.doesNotMatch(el("status").textContent,/YouTube query 1\/5/);
        })().catch(err=>{console.error(err);process.exitCode=1;});
        """
        result = subprocess.run(
            ["node", "-"],
            input=f"const APP={json.dumps(script)};\n{tests}",
            text=True,
            capture_output=True,
            timeout=10,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
