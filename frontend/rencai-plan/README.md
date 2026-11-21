# 人才培养方案管理系统 · 前端

React 19 + Vite 7 + TanStack Query。纯 SPA，所有数据走后端接口，没有本地存储。

## 跑起来

```bash
npm install
npm run dev            # 默认把 /api 转发到 http://127.0.0.1:8000
```

后端在别的地址就：

```bash
VITE_API_TARGET=http://192.168.1.10:8000 npm run dev
```

## 构建部署

```bash
npm run build          # 先 tsc --noEmit，再打包到 dist/
```

`dist/` 是一堆静态文件，丢到 nginx 任意目录下即可（`base: "./"`，子路径也能跑）。
**必须把 `/api` 转到后端**，前端不处理跨域：

```nginx
server {
    root /srv/rencai/dist;
    location / { try_files $uri /index.html; }   # SPA 路由兜底
    location /api/ {
        proxy_pass http://127.0.0.1:8000/;       # 末尾斜杠会吃掉 /api 前缀
        proxy_set_header Host $host;
        client_max_body_size 50m;                # 配套材料上传
    }
}
```

要改接口前缀就设 `VITE_API_BASE`（构建时读取）。

## 代码结构

```
src/lib/api/      接口层：client.ts 管 token 和报错，index.ts 是按模块分组的调用
src/lib/auth.tsx  登录态、角色判断（can.editPlan 等）
src/lib/queries.ts TanStack Query 的 key 和 hook，useApiMutation 统一弹报错
src/lib/schedule.ts 进程表格子表达式的解析/格式化，和后端 app/schedule.py 一一对应
src/components/schedule-table.tsx  附表1 编辑器（16 列，手写表格，见文件头注释）
```

`src/lib/schedule.ts` 和后端那份是两套实现，靠 `schedule.test.ts` 的 21 个用例对齐。
改任何一边都要跑 `npm test`，并且同步改另一边——屏幕上的数和导出的 Word 必须一致。

## 测试

```bash
npm test        # 21 个，覆盖 2（2-19）/ 0.5+※（10-17）/ △ / （4）等真实写法
npm run lint
```
