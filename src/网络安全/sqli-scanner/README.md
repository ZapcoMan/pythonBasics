# sqli-scanner — 自动化 SQL 注入扫描器

红队授权测试用：**爬取表单与参数 → 自动判定注入点 → 布尔盲注 + 时间盲注 → 导出可复现 payload 列表**。

## 目录结构

```
sqli-scanner/
├── run.py              # 直接运行入口
├── sqlinject/
│   ├── crawler.py      # 表单/链接/GET 参数爬取
│   ├── payloads.py     # 探测 payload + 8 种 WAF 绕过变体
│   ├── blind.py        # 布尔盲注 + 时间盲注判定引擎
│   ├── detector.py     # 注入点自动判定（报错→布尔→时间）
│   ├── reporter.py     # JSON/CSV/HTML 报告导出
│   └── runner.py       # 主控 CLI
└── tests/
```

## 使用

```bash
# 基本扫描
python run.py http://target.com/

# 指定输出报告（json/csv/html）
python run.py http://target.com/ -o report.json
python run.py http://target.com/ -o report.html

# 带 Cookie（登录态）
python run.py http://target.com/ --cookie "PHPSESSID=xxx" -o report.json

# 多线程加速（爬取 + 检测并发，默认 10）
python run.py http://target.com/ --threads 30

# 只做时间盲注（慢但准）
python run.py http://target.com/ --no-bool

# 查看所有内置 payload
python run.py --list-payloads
```

## 检测流程

1. **爬取（多线程）**：从种子 URL 并发抓取页面，提取 `<form>` 表单（action/method/input）、链接 GET 参数、JS 内嵌 URL
2. **报错型探测**：注入 `'`、`"`、`OR 1=1` 等，匹配 SQL 错误特征串
3. **布尔盲注**：发送 `AND 1=1` / `AND 1=2` 成对 payload，比对响应长度差异（默认阈值 10%）
4. **时间盲注**：注入 `SLEEP(5)` / `pg_sleep(5)` / `WAITFOR DELAY` 等，测量响应耗时（默认阈值 4s）
5. **检测（多线程）**：`detect_many` 用线程池并发检测目标，`--threads` 控制并发数
6. **导出**：命中注入点连同完整 payload 导出为 JSON/CSV/HTML

## 内置 WAF 绕过变体

每个报错 payload 自动生成 8 种绕过变体：URL 编码、双重 URL 编码、十六进制、内联注释、大小写混合、空白替换、CONCAT/CHAR 拼接。

## 报告字段

`url` / `method` / `param` / `type`（error/boolean/time）/ `error_payload` / `bool_true` / `bool_false` / `time_payload` / `time_dbms` / `time_elapsed`
