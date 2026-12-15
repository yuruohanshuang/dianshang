PAGE_HEAD = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>客服 Agent 控制台</title>
<style>
:root{--bg:#0f1115;--panel:#171a21;--line:#252a34;--txt:#e6e9ef;--dim:#8b93a3;
      --ok:#3fb950;--warn:#d29922;--err:#f85149;--accent:#4493f8;--side:#12151b}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--txt);
     font:13px/1.6 -apple-system,"Segoe UI","Microsoft YaHei",sans-serif}
.layout{display:flex;height:100vh;overflow:hidden}

/* 侧栏 */
.side{width:190px;background:var(--side);border-right:1px solid var(--line);
      display:flex;flex-direction:column;flex-shrink:0}
.brand{padding:16px 16px 12px;font-size:14px;font-weight:600;letter-spacing:.02em;
       border-bottom:1px solid var(--line)}
.brand small{display:block;color:var(--dim);font-size:11px;font-weight:400;margin-top:2px}
.nav{padding:8px 0;flex:1;overflow-y:auto}
.nav a{display:flex;align-items:center;gap:9px;padding:9px 16px;color:var(--dim);
       text-decoration:none;font-size:13px;border-left:2px solid transparent}
.nav a:hover{background:#1a1e26;color:var(--txt)}
.nav a.on{background:#1b2029;color:var(--txt);border-left-color:var(--accent)}
.nav .ico{width:15px;text-align:center;opacity:.8}
.side-foot{padding:10px 16px;border-top:1px solid var(--line);
           color:var(--dim);font-size:11px}

/* 主区 */
.main{flex:1;overflow-y:auto;padding:18px 22px}
.page{display:none}
.page.on{display:block}
h1{font-size:17px;margin:0 0 14px;font-weight:600}
h2{font-size:13px;margin:20px 0 10px;color:var(--dim);font-weight:600;
   letter-spacing:.04em}

/* 卡片 */
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));
       gap:10px;margin-bottom:16px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:7px;
      padding:11px 13px}
.card .k{color:var(--dim);font-size:11px}
.card .v{font-size:20px;font-weight:600;margin-top:2px;
         font-variant-numeric:tabular-nums}
.card .s{color:var(--dim);font-size:11px}

/* 表格 */
table{width:100%;border-collapse:collapse;font-size:12.5px;
      background:var(--panel);border:1px solid var(--line);border-radius:7px;
      overflow:hidden}
th,td{padding:8px 11px;text-align:left;border-bottom:1px solid var(--line);
      vertical-align:top}
th{color:var(--dim);font-weight:500;font-size:11px;background:#141821}
tr:last-child td{border-bottom:none}
tbody tr:hover{background:#1b1f27}

/* 标签 */
.tag{display:inline-block;padding:1px 7px;border-radius:20px;font-size:11px;
     border:1px solid transparent;white-space:nowrap}
.t-reply{background:rgba(63,185,80,.15);color:var(--ok);border-color:rgba(63,185,80,.3)}
.t-handoff{background:rgba(210,153,34,.15);color:var(--warn);border-color:rgba(210,153,34,.3)}
.t-skip,.t-start,.t-stop,.t-takeover{background:rgba(139,147,163,.13);color:var(--dim);border-color:var(--line)}
.t-error{background:rgba(248,81,73,.15);color:var(--err);border-color:rgba(248,81,73,.3)}

/* 表单 */
textarea,input,select{background:#0b0d11;border:1px solid var(--line);color:var(--txt);
  border-radius:6px;padding:8px 10px;font:inherit;width:100%;outline:none}
textarea:focus,input:focus,select:focus{border-color:var(--accent)}
textarea{resize:vertical;min-height:120px;font-family:ui-monospace,Consolas,monospace;
         font-size:12px;line-height:1.55}
label{display:block;color:var(--dim);font-size:11px;margin:10px 0 4px}
button{background:var(--accent);color:#fff;border:none;border-radius:6px;
       padding:7px 14px;font:inherit;cursor:pointer}
button:hover{filter:brightness(1.1)}
button.ghost{background:transparent;border:1px solid var(--line);color:var(--dim)}
button.ghost:hover{color:var(--txt);border-color:var(--dim)}
button.danger{background:transparent;border:1px solid rgba(248,81,73,.4);color:var(--err)}
.row{display:flex;gap:10px;align-items:flex-end}
.row>*{flex:1}
.row>button{flex:0 0 auto}
.muted{color:var(--dim);font-size:11.5px}
.empty{padding:26px;text-align:center;color:var(--dim)}
.mono{font-family:ui-monospace,Consolas,monospace;font-variant-numeric:tabular-nums}
.bar{height:5px;background:var(--line);border-radius:3px;overflow:hidden;margin-top:4px}
.bar>i{display:block;height:100%;background:var(--accent)}
pre{background:#0b0d11;border:1px solid var(--line);border-radius:6px;
    padding:11px;overflow:auto;font-size:12px;line-height:1.5;max-height:340px}
.msg{padding:7px 10px;border-radius:6px;margin-bottom:6px;max-width:78%;font-size:12.5px}
.msg.user{background:#1e2631;border:1px solid #2a3646}
.msg.agent{background:#152a1c;border:1px solid #1f4429;margin-left:auto}
.msg.human{background:#2a2416;border:1px solid #4a3d1c;margin-left:auto}
.msg .who{font-size:10.5px;color:var(--dim);margin-bottom:2px}
.toast{position:fixed;right:18px;bottom:18px;background:#1e2430;border:1px solid var(--line);
       padding:10px 15px;border-radius:7px;font-size:12.5px;opacity:0;
       transition:opacity .2s;pointer-events:none;z-index:99}
.toast.on{opacity:1}
.kv{display:grid;grid-template-columns:88px 1fr;gap:5px 12px;font-size:12.5px}
.kv .k{color:var(--dim)}
</style>
</head>
<body>
<div class="layout">
  <aside class="side">
    <div class="brand">客服 Agent<small>控制台</small></div>
    <nav class="nav">
      <a href="#monitor" data-page="monitor" class="on"><span class="ico">◉</span>监控台</a>
      <a href="#kb" data-page="kb"><span class="ico">▤</span>知识库</a>
      <a href="#sandbox" data-page="sandbox"><span class="ico">⌕</span>测试沙盒</a>
      <a href="#conv" data-page="conv"><span class="ico">✉</span>会话记录</a>
      <a href="#settings" data-page="settings"><span class="ico">⚙</span>设置</a>
      <a href="#about" data-page="about"><span class="ico">?</span>关于</a>
    </nav>
    <div class="side-foot" id="foot">连接中…</div>
  </aside>

  <main class="main">
    <div class="page on" id="page-monitor">
      <h1>监控台</h1>
      <div class="cards" id="cards"></div>
      <h2>实时事件</h2>
      <div id="events"></div>
      <h2>轮询心跳</h2>
      <div id="beats"></div>
    </div>

    <div class="page" id="page-kb">
      <h1>知识库</h1>
      <div class="row" style="margin-bottom:8px">
        <div class="muted" id="kb-stat">加载中…</div>
        <button class="ghost" onclick="loadKb()">刷新</button>
      </div>
      <div id="kb-list"></div>
      <h2>添加资料</h2>
      <label>名称</label>
      <input id="kb-name" placeholder="例如：新品资料、活动规则">
      <label>资料正文（粘贴即可，支持商品参数 / 价格 / 政策等）</label>
      <textarea id="kb-text" placeholder="商品：260g纯棉T恤&#10;价格：日常89元，活动69元&#10;颜色：本白、黑、蓝&#10;..."></textarea>
      <div class="row" style="margin-top:10px">
        <div class="muted">由大模型自动拆成问答对，答案只从原文提取，不改写</div>
        <button onclick="importKb()" id="kb-import-btn">导入并解析</button>
      </div>
      <div id="kb-import-result" style="margin-top:12px"></div>
    </div>

    <div class="page" id="page-sandbox">
      <h1>测试沙盒</h1>
      <p class="muted">输入一句顾客可能会说的话，看系统会怎么回答。不会真的发出去。</p>
      <label>顾客问题</label>
      <div class="row">
        <input id="sb-query" placeholder="例如：多久发货 / 165cm 55kg 穿什么码 / 能便宜点吗">
        <button onclick="runTest()" id="sb-btn">测试</button>
      </div>
      <div id="sb-result" style="margin-top:14px"></div>
    </div>

    <div class="page" id="page-conv">
      <h1>会话记录</h1>
      <div class="row" style="margin-bottom:8px">
        <div class="muted">点击查看详情，可暂停该会话的自动回复</div>
        <button class="ghost" onclick="loadConvs()">刷新</button>
      </div>
      <div id="conv-list"></div>
      <div id="conv-detail" style="margin-top:14px"></div>
    </div>

    <div class="page" id="page-settings">
      <h1>设置</h1>
      <h2>大模型</h2>
      <div id="llm-status"></div>
      <p class="muted">修改 API key 需编辑项目根目录的 .env 文件，改完重启生效。</p>

      <h2>运行参数</h2>
      <label>活跃轮询间隔（秒）</label>
      <input id="st-interval" type="number" step="0.5" min="0.5">
      <label>空闲退避间隔（秒）</label>
      <input id="st-idle" type="number" step="1" min="1">
      <label>转人工置信度阈值</label>
      <input id="st-conf" type="number" step="0.05" min="0" max="1">
      <label>检索信号阈值</label>
      <input id="st-signal" type="number" step="0.05" min="0" max="1">
      <div style="margin-top:14px">
        <button onclick="saveSettings()">保存</button>
      </div>
      <p class="muted">参数保存后需重启轮询器生效。</p>
    </div>

    <div class="page" id="page-about">
      <h1>关于</h1>
      <div class="kv">
        <div class="k">系统</div><div>电商客服自动应答 Agent</div>
        <div class="k">架构</div><div>意图识别 → RAG 检索 → LLM 生成 → 护栏校验 → 转人工</div>
        <div class="k">接入</div><div>CDP 驱动拼多多商家网页版客服工作台</div>
        <div class="k">安全</div><div>只发往当前店铺，发送前校验会话 ID，双重回读确认</div>
      </div>
      <h2>注意事项</h2>
      <p class="muted">
        · 通过自动化操作网页违反平台协议，存在风控风险，仅建议自用与学习<br>
        · 发送失败不会重发，避免重复打扰顾客<br>
        · 人工介入的会话会自动停止自动回复
      </p>
    </div>
  </main>
</div>
<div class="toast" id="toast"></div>
"""
