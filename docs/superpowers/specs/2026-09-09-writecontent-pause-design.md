# 设计:一键编写正文「暂停/继续」(整批硬停 + 只写未完成)

日期:2026-09-09
状态:待用户认可

## 1. 目标与背景

「一键编写」把整本标书的所有正文节点一次性并发生成(6 线程),跑起来动辄很久且**无法打断**——中途想改需求/先看已生成部分时只能干等或断连放弃。本次为它加「暂停 / 继续」:点暂停立即停(在跑的作废、不落库),已写部分保留;点继续只重新生成**未完成**的节点。

采用方案 B(硬停 + 作废重写 + 续写只写未完成),不做流式中途续字。

## 2. 范围

**做:**
- 后端:暂停注册表 `_PAUSE_EVENTS`(task_id → Event);主循环查暂停、`executor.shutdown(cancel_futures=True)` 停并发池、下发 `batch_paused` SSE;`_build_and_stream` 增 `only_remaining` 过滤未完成节点。
- 路由:`/api/writecontent/pause/`。
- 前端 `stpeFour.vue`:"一键编写"旁加「暂停」;暂停态按钮变「继续剩余」(重发 only_remaining);处理 `batch_paused`。

**不做(留后续):**
- 流式 LLM 中途真暂停/续字(LLM 无法强杀,在跑 ≤6 个让它自然结束不落库)。
- 暂停状态落库持久化跨进程/重启恢复(进程内注册表,单进程 uvicorn 够用)。
- 前端"继续"记忆节点列表的本地持久化(判定靠后端 status,刷新不丢)。

## 3. 关键架构决策(已获用户认可:方案 B)

### 3.1 硬停 + 在跑作废不落库 ✅
点暂停 → 主循环退出 → `question_complete` 的落库在主循环内,主循环退出后**在跑节点完成事件无人消费 → 不落库**,作废重写。已落库(status=1)节点保留。

### 3.2 续写只写未完成节点 ✅
`_build_and_stream` 组装 questions 时按 `TaskCatalogueFull.status != 1` 过滤,只保留未完成节点走既有并发链路。判定靠后端 status,前端/刷新不丢。

## 4. 技术方案

### 4.1 后端暂停注册表 + 主循环查暂停

`write_full_content.py` 模块级:

```python
import threading

# 进程内暂停注册表:task_id -> Event。写正文 SSE 主循环每轮检查;暂停端点置位。
_PAUSE_EVENTS: dict[int, threading.Event] = {}
_PAUSE_LOCK = threading.Lock()


def _pause_event(task_id: int) -> threading.Event:
    with _PAUSE_LOCK:
        ev = _PAUSE_EVENTS.get(task_id)
        if ev is None:
            ev = threading.Event()
            _PAUSE_EVENTS[task_id] = ev
        return ev


def _mark_pause(task_id: int) -> None:
    _pause_event(task_id).set()


def _clear_pause(task_id: int) -> None:
    with _PAUSE_LOCK:
        _PAUSE_EVENTS.pop(task_id, None)
```

`event_stream_concurrent` 主循环改造为**显式 executor(不用 `with` 上下文)**,以便暂停路径能 `shutdown(wait=False, cancel_futures=True)` 立即返回,不被在跑节点阻塞。现结构(601-603)是:

```python
        futures = []
        with ThreadPoolExecutor(max_workers=6) as executor:
            for q in questions:
                futures.append(executor.submit(_llm_worker, q))
            ...
```

改为显式持有 + 手动收尾:

```python
        executor = ThreadPoolExecutor(max_workers=6)
        paused = False
        try:
            futures = [executor.submit(_llm_worker, q) for q in questions]
            # …… 主循环(while active)照旧;在 except queue.Empty 分支加暂停检查:
            #     if _pause_event(task_id).is_set():
            #         paused = True
            #         yield f"event: batch_paused\ndata: {json.dumps({'message': '已暂停,已写部分保留'})}\n\n"
            #         break
            #     if all(f.done() for f in futures) and central_queue.empty():
            #         break
            #     continue
        finally:
            # 暂停:立即返回,取消排队中未启动 future,在跑 ≤6 个让其自然结束(结果不落库)
            if paused:
                executor.shutdown(wait=False, cancel_futures=True)
            else:
                executor.shutdown(wait=True)   # 正常/异常收尾:等全部结束(与原 with 一致)
            _clear_pause(task_id)              # 清理注册表,避免 task_id 泄漏
```

关键点:
- 所有节点是**一次性全量 submit**,max_workers=6 只同时跑 6 个,其余在池内排队。`cancel_futures=True` 取消的是**排队中尚未启动**的节点;已在跑的 ≤6 个无法真杀,`wait=False` 不阻塞、让其后台自然结束——其 `done` 事件在主循环已 break 后无人消费 → **不落库,作废**,与方案 B 一致。
- 原 `with` 退出 `shutdown(wait=True)` 会阻塞直到在跑节点结束(最长 600s 超时),与"立即停"矛盾,故暂停分支必须 `wait=False`。
- 现有 `with` 块后的 `cancel_event.set()` / future 异常检查(futures 列表)逻辑保留,移到 `finally` 后或 else 分支内,保持正常路径行为不变。

### 4.2 暂停端点

`write_full_content.py` 新增 `PauseWrite(View)`:

```python
class PauseWrite(View):
    """一键正文编写暂停:置暂停标记,SSE 主循环据此停止派发新节点。"""
    async def post(self, request):
        try:
            body = json.loads(request.body) if request.body else {}
        except Exception:
            body = {}
        task_id = body.get('task_id')
        if not task_id:
            return JsonResponse({'code': 400, 'msg': '缺少 task_id'})
        _mark_pause(task_id)
        return JsonResponse({'code': 2000, 'msg': '已发送暂停'})
```

`urls.py`:

```python
path('writecontent/pause/', csrf_exempt(PauseWrite.as_view()), name='writeContentPause'),
```

### 4.3 续写:only_remaining 过滤未完成节点

`WriteContent.post` 读 body 增加:

```python
        only_remaining = body.get('only_remaining', False)
```

`_build_and_stream(self, task_id, current, isrewrite, data, only_remaining=False)` 把 `only_remaining` 传给 `event_stream_concurrent`。

> `only_remaining` 仅在**批量路径**(前端一键/继续,`current` 为空)有意义;单节点编写(`current` 有值)本就走"只写该节点",不受影响。实现时在 `_build_and_stream` 内只把 `only_remaining` 透传给批量路径的 `event_stream_concurrent` 调用即可。

`event_stream_concurrent(cata_info, task_id, write_style, zixin_info=None, business_templates=None, only_remaining=False)` 内,在建 `questions` 前算未完成 id 集:

```python
        # 续写过滤:only_remaining 时只保留未完成(status != 1)的节点
        remaining_ids: set[int] = set()
        if only_remaining:
            remaining_ids = set(
                TaskCatalogueFull.objects.filter(task_id=task_id)
                .exclude(status=1)
                .values_list('id', flat=True)
            )
```

questions 组装循环(456 行 `for cata_chapter in cata_info:` → 460 行 `for cata in cata_chapter['node_data']:`)顶部加:

```python
                    if only_remaining and cata.get('content_id') not in remaining_ids:
                        continue
```

注:商务标/技术标共用该 questions 循环,过滤在循环顶部即可;`content_id` 即 `TaskCatalogueFull.id`,与 `remaining_ids` 的 id 对齐。

### 4.4 前端 stpeFour.vue

- `fh-actions` 工具栏(一键编写旁)加暂停/继续:
  - 默认态:「一键编写」+「暂停」(暂停 disabled 直到开始编写,`isSeccess` true 才可用)。
  - `isPaused` ref:暂停中一键按钮切为「继续剩余」→ `oneClick({task_id, only_remaining: true}, true)`。
- `writecontent` 的 SSE `on('message')` 增加对 `batch_paused` 识别:

```js
    } else if(event.data.includes('batch_paused')){
      isPaused.value = true
      sseClient.close()  // 断当前 SSE;已渲染/已落库内容保留,按钮切「继续剩余」
    }
```

- 「暂停」点击处理:`POST api/writecontent/pause/ {task_id}` 置后端标记 → `sseClient.close()` 断当前 SSE(双保险;后端主循环收暂停自 break,前端断连兜底)。`oneClick`/`isRewrite` 里既有对旧 `sseClient` 的 `close()`(546-547)保留,避免并发双连。

## 5. 影响面与改动点清单

| 文件 | 改动 |
|---|---|
| `write_full_content.py` | + `_PAUSE_EVENTS`/`_pause_event`/`_mark_pause`/`_clear_pause`;主循环查暂停 + `batch_paused` 事件 + `cancel_futures=True`;`WriteContent.post` 读 `only_remaining`;`_build_and_stream` 传参;`event_stream_concurrent` questions 过滤未完成;新 `PauseWrite(View)` |
| `zhibiao/urls.py` | + `writecontent/pause/` 路由 |
| `stpeFour.vue` | 工具栏按钮组(一键编写/暂停/继续剩余);`batch_paused` 事件;暂停时 `close()` 现有 SSE;暂停 POST |

## 6. 测试

- 后端单测(`zhibiao/tests/`):
  - `_pause_event`/`_mark_pause`/`_clear_pause` 置位与清理。
  - questions 过滤:构造 task 下部分节点 status=1,`only_remaining=True` 时只含未完成;`False` 时全量。(用现有 test 基建建 task + 目录树节点)
  - `PauseWrite` 端点:POST 置位、缺 task_id 返回 400。
- 手动/集成:起服务一键编写中途点暂停,观察收 `batch_paused`、已写节点保留、未写不落库;点继续剩余只生成未完成节点。

## 7. 迁移/回滚

- 纯增量:新端点 + 主循环新增暂停分支(默认不暂停,行为不变)+ 前端按钮默认不显示暂停态。回滚:关按钮/删端点即可。
- `only_remaining=False` 时行为与现状完全一致。
- 无数据迁移。

## 8. 待确认

- 在跑 ≤6 个节点主循环 break 后其完成事件丢弃不落库 —— 用户已认可(方案 B)。
- 续写判定 `status != 1`。注意:模板/手动节点(非 generated)status 若为 1 也会被跳过,符合"已写保留";若某节点是用户手动填的但想被 AI 续写,则不在「未完成」语义内(仍可点节点级「开始编写」强制覆盖)。
- 暂停端点进程内注册表:单进程 uvicorn 够用;若后续多 worker/多进程需落库或 Redis,留待扩展。
