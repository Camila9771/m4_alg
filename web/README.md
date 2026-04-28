# BM4 可调节潜力评估 Web 可视化

## 启动

推荐直接使用 Docker，在仓库根目录执行：

```bash
docker build -t bm4-web:latest .
docker run --rm -p 8000:8000 --name bm4-web bm4-web:latest
```

如果希望算法输出写回宿主机：

```bash
docker run --rm -p 8000:8000 --name bm4-web \
  -v "$PWD/docs/5-部署算法/BM4Output:/app/docs/5-部署算法/BM4Output" \
  -v "$PWD/docs/5-部署算法/ParamIdentificationOutput:/app/docs/5-部署算法/ParamIdentificationOutput" \
  bm4-web:latest
```

也可以使用 `docker compose up -d --build`。

## 本地 Python 启动

在仓库根目录执行：

```bash
pip install -r web/requirements.txt
uvicorn web.app:app --reload --host 127.0.0.1 --port 8000
```

浏览器访问：

```text
http://127.0.0.1:8000
```

## 接口

- `GET /api/time-scales`：查询实时、快速、日内、日前四类时间尺度。
- `GET /api/results/{time_scale}`：读取指定时间尺度的 BM4-2/BM4-3 算法结果。
- `POST /api/run`：触发 `docs/5-部署算法/BM4Pipeline.py` 重新计算指定时间尺度，并返回最新结果。

`time_scale` 可取 `realtime`、`fast`、`intraday`、`dayahead`。

如果算法依赖安装在单独的 Python 环境中，可以用 `BM4_PYTHON` 指定算法运行解释器：

```bash
BM4_PYTHON=/path/to/python uvicorn web.app:app --host 127.0.0.1 --port 8000
```
