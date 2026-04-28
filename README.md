# BM4 可调节潜力评估 Web 可视化

## Docker 运行

构建镜像：

```bash
docker build -t bm4-web:latest .
```

启动服务：

```bash
docker run --rm -p 8000:8000 --name bm4-web bm4-web:latest
```

浏览器访问：

```text
http://localhost:8000
```

如果希望算法重新运行后的 `BM4Output` 写回宿主机：

```bash
docker run --rm -p 8000:8000 --name bm4-web \
  -v "$PWD/docs/5-部署算法/BM4Output:/app/docs/5-部署算法/BM4Output" \
  -v "$PWD/docs/5-部署算法/ParamIdentificationOutput:/app/docs/5-部署算法/ParamIdentificationOutput" \
  bm4-web:latest
```

也可以用 Compose：

```bash
docker compose up -d --build
docker compose logs -f bm4-web
```

停止：

```bash
docker compose down
```

## 接口

- `GET /api/time-scales`：查询实时、快速、日内、日前四类时间尺度。
- `GET /api/results/{time_scale}`：读取指定时间尺度的 BM4-2/BM4-3 算法结果。
- `POST /api/run`：触发 `docs/5-部署算法/BM4Pipeline.py` 重新计算指定时间尺度，并返回最新结果。

`time_scale` 可取 `realtime`、`fast`、`intraday`、`dayahead`。
