"""立创开源硬件平台的公开工程检索和 BOM 表读取。"""

import json
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path
from urllib.parse import quote

from astra import HIDE
from bom import parse, project_url
from catalog import short

SCRIPT = r"""
const t=await createTaskSpace(NAME),p=t.page("p1")
const result={}
try{
  await p.goto(URL_IN).catch(e=>{if(!String(e).includes("navigation committed"))throw e})
  if(new URL(await p.url()).hostname!=="oshwhub.com")throw Error()
  if(FIND){
    await p.waitForFunction(()=>[...document.links].some(a=>/简介[:：]/.test(a.innerText)),undefined,{timeout:12000}).catch(()=>{})
    result.list=await p.evaluate(()=>[...document.links].filter(a=>a.hostname==="oshwhub.com"&&/^\/[^/]+\/[^/]+$/.test(a.pathname)&&a.innerText.trim().length>3&&a.innerText.includes('\n')).map(a=>{
      const lines=a.innerText.trim().split('\n').filter(Boolean)
      return {title:lines.at(-1).slice(0,80),description:lines[0].slice(0,130),url:a.origin+a.pathname}
    }).slice(0,15))
  }else{
    await p.waitForFunction(()=>[...document.querySelectorAll('table')].some(e=>/Designator|位号/i.test(e.innerText)),undefined,{timeout:15000})
    const snapshot=await p.snapshot({scope:"full_page"})
    const x=snapshot.split('\n').filter(s=>s.includes('loc=role:button[name="展开"]'))
    if(x.length===1){
      const ref=x[0].match(/ref=(\d+)/)?.[1]
      if(ref)await p.click('@'+ref)
      await p.waitForFunction(()=>[...document.querySelectorAll("button")].some(b=>b.innerText.trim()==='收起'),undefined,{timeout:3000}).catch(()=>{})
    }
    Object.assign(result,await p.evaluate(()=>{
      const table=[...document.querySelectorAll("table")].find(e=>/Designator|位号/i.test(e.innerText))
      const rows=Array.from(table.rows).map(r=>Array.from(r.cells).map(c=>c.innerText.trim().slice(0,350)))
      const desc=(document.body.innerText.split("打开设计图").pop()||"").split('\n设计图')[0].slice(0,500)
      return {rows,title:document.title.split(' - ')[0],desc,incomplete:[...document.querySelectorAll("button")].some(b=>b.innerText.trim()==='展开')||!!document.querySelector('.ant-pagination-next:not(.ant-pagination-disabled)')}
    }))
  }
}catch(e){result.error=true}
console.log("XJ_DATA "+JSON.stringify(result))
"""


def look(q, find=False):
    exe = shutil.which("ego-browser") or str(
        Path.home() / ".local/share/ego/active_version_dir/ego-browser.exe"
    )
    if not Path(exe).is_file():
        raise ValueError(
            "没有检测到 Ego Lite。可在立创开源硬件平台下载或复制整张 BOM 再导入。"
        )
    url = (
        "https://oshwhub.com/search?wd=" + quote(q[:100], safe="")
        if find
        else project_url(q)
    )
    name = "XJ-" + uuid.uuid4().hex[:12]
    with tempfile.TemporaryDirectory() as d:

        def call(n, src):
            path = Path(d) / f"read-{n}.mjs"
            path.write_text(src, encoding="utf-8")
            return subprocess.run(
                [
                    exe,
                    "nodejs",
                    "-e",
                    "await import(" + json.dumps(path.as_uri()) + ")",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=70,
                creationflags=HIDE,
            ).stdout.decode("utf-8", "replace")

        try:
            resp = call(
                1,
                "const NAME="
                + json.dumps(name)
                + ",URL_IN="
                + json.dumps(url)
                + ",FIND="
                + json.dumps(find)
                + ";\n"
                + SCRIPT,
            )
        finally:
            try:
                call(
                    2,
                    'const t=await useTaskSpace("'
                    + name
                    + '");await t.finish({keep:[]})',
                )
            except Exception:
                pass
    obj = next(
        (
            json.loads(v.split("XJ_DATA ", 1)[1])
            for v in resp.split("\n")
            if "XJ_DATA {" in v
        ),
        {},
    )
    if find and not obj.get("list"):
        raise ValueError("未取得公开工程，请检查关键词、网络或直接粘贴项目链接。")
    if find and obj.get("list"):
        return {"projects": obj["list"], "url": url}
    if not obj.get("rows") or obj.get("incomplete"):
        raise ValueError(
            "未取得完整的公开 BOM。请检查项目是否公开或有分页，可下载后导入。"
        )
    return {
        "url": url,
        "title": short(obj.get("title")),
        "desc": short(obj.get("desc"), 500),
        "rows": parse(obj["rows"]),
        "quotes": [],
    }
