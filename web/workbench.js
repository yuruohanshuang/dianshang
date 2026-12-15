(() => {
  const byId = id => document.getElementById(id);
  const presets = {
    "DeepSeek": ["https://api.deepseek.com", "deepseek-chat"],
    "通义千问": ["https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen-plus"],
    "智谱": ["https://open.bigmodel.cn/api/paas/v4", "glm-4-flash"],
    "Kimi": ["https://api.moonshot.cn/v1", "moonshot-v1-8k"],
    "OpenAI": ["https://api.openai.com/v1", "gpt-4o-mini"]
  };
  const fields = ["shop_name","llm_base_url","llm_model","embed_backend","ollama_model","handoff_threshold"];
  function handle(id, fn) {
    const button = byId(id);
    button.onclick = async () => {
      button.disabled = true;
      try { await fn(); }
      catch(e) {
        let message = e.message;
        try { message = JSON.parse(message).detail || message; } catch {}
        showToast(typeof message === "string" ? message : "请检查表单内容", "error");
      } finally { button.disabled = false; }
    };
  }
  for (const k of Object.keys(presets)) byId("provider").add(new Option(k,k));
  byId("provider").onchange = () => {
    const entry = presets[byId("provider").value];
    if(entry) [byId("llm_base_url").value,byId("llm_model").value] = entry;
  };
  function showSettings(s) {
    fields.forEach(k => byId(k).value = s[k]);
    byId("provider").value = "";
    byId("llm_api_key").value = "";
    byId("clearKey").checked = false;
    byId("llm_api_key").placeholder = s.key_set ? "已配置，留空保留原密钥" : "未配置，可使用模板模式";
    byId("saveModel").disabled = false;
  }
  api("/api/settings").then(showSettings).catch(() => showToast("读取配置失败","error"));
  handle("saveModel",async () => {
    const data = Object.fromEntries(fields.map(k => [k,byId(k).value.trim()]));
    data.llm_api_key = byId("llm_api_key").value.trim();
    data.clear_key = byId("clearKey").checked;
    if(data.clear_key && !confirm("确定清除本地模型密钥？")) return;
    showSettings(await api("/api/settings",{method:"POST",body:JSON.stringify(data)}));
    await loadHealth();
    showToast("已保存，下次咨询使用新设置","ok");
  });
  handle("testModel",async () => {
    await api("/api/settings/test",{method:"POST"});
    showToast("已保存的模型连接正常","ok");
  });
  handle("searchBtn",async () => {
    const query = byId("searchQuery").value.trim();
    if(!query) return;
    const params = new URLSearchParams({q:query,product_id:byId("searchScope").value});
    const data = await api("/api/search?"+params);
    byId("searchResult").textContent = (data.fallback ? "本地向量服务不可用，已使用词法检索。\n" : "") +
      data.items.map((d,i) => (i+1)+" · "+d.title+"  ["+d.scope+"]\n"+d.content).join("\n\n");
  });
  const resetPreview = () => {
    byId("docResults").replaceChildren();
    byId("docCommit").hidden = true;
  };
  for (const id of ["docFile","docText","docTitle","docAI","docScope"]) byId(id).oninput = resetPreview;
  handle("docPreview",async () => {
    resetPreview();
    const file = byId("docFile").files[0], text = byId("docText").value.trim();
    if(!file && !text) throw Error("请上传文件或粘贴正文");
    if(file && text) throw Error("一次请选择一种来源，文件或正文");
    const body = new FormData();
    if(file) body.append("file",file);
    body.append("text",text);
    body.append("title",byId("docTitle").value);
    body.append("use_llm",byId("docAI").checked);
    const response = await fetch("/api/documents/preview",{method:"POST",body});
    if(!response.ok) throw Error(await response.text());
    const data = await response.json();
    for(const row of data.items) {
      const item = document.createElement("div");
      item.className = "review-row";
      const title = document.createElement("input"), answer = document.createElement("textarea");
      title.type = "text"; title.value = row.title; answer.value = row.content; answer.rows = 3;
      const remove = document.createElement("button");
      remove.className = "btn small"; remove.textContent = "移除"; remove.onclick = () => item.remove();
      item.append(title,remove,answer);
      byId("docResults").append(item);
    }
    byId("docCommit").hidden = false;
    showToast("已解析 "+data.items.length+" 条，请核对内容后入库");
  });
  handle("docCommit",async () => {
    const items = [...byId("docResults").children].map(row => ({
      title:row.querySelector("input").value.trim(),content:row.querySelector("textarea").value.trim()
    }));
    if(!items.length) throw Error("没有待导入的内容");
    const result = await api("/api/documents/commit",{method:"POST",
      body:JSON.stringify({product_id:byId("docScope").value,items})});
    resetPreview();
    for(const id of ["docFile","docText","docTitle"]) byId(id).value = "";
    byId("docAI").checked = false;
    await loadKbDocs();
    showToast("已保存 "+result.count+" 条知识，检索已更新","ok");
  });
})();
