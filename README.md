# 1. 运行项目测试

## 1.1. 项目代码说明

- `data-agent`：后端项目
- `data-agent_frontend`：前端项目
- `docker`：后端支撑服务（mysql数据库、qdrant向量索引库和es全文索引库）

## 1.2. 通过docker安装中间件启动服务

- 启动`windows版本docker`（docker desktop）


- 加载安装本地镜像

  ```
  ...\3.代码\docker> docker load -i all-images.tar
  ```

![image-20260901075200128](assets\image-20260901075200128.png)


  ![image-20260820093448881](.\assets\image-20260820093448881-17881349292211.png)

- 停止已有的mysql服务（前期课程安装自动启动的）

  ```
  - 停止原有的mysql服务（前期课程安装自动启动的）： 任务管理器 -> 服务 -> MYSQL服务 -> 右键“停止”
  - 将原有的mysql服务的启动方式设置为手动：MYSQL服务 -> 右键“打开服务” -> MYSQL服务 -> 右键“属性”设置为手动
  ```

- 启动容器服务

  ```
  ...\3.代码\docker> docker compose up -d
  ```

  ![image-20260820092602269](assets\image-20260820092602269-17881349292212.png)

  ![image-20260820093628407](assets\image-20260820093628407.png)



## 1.3. 构建知识库

在项目根目录执行构建命令。MySQL `edu` 需要已有业务表与数据，并在 `conf/app_config.yaml` 配好 MySQL、Elasticsearch、Qdrant 和向量化服务的地址。向量化服务应使用与配置相符的模型，默认是 1024 维的 BGE 模型。

```powershell
uv run -m app.scripts.build_meta_knowledge
```

脚本会创建缺失的 `edu_meta` 库和表，按 `conf/meta_config.yaml` 校验并抽取 `edu` 的字段样例。构建成功后，`edu_meta.knowledge_build` 记录当前发布的 Elasticsearch 索引和两个 Qdrant 集合的完整名称。每次重建使用新的名称，旧版本保留给仍在执行的查询。构建失败时可按日志排查并重新运行。

## 1.4. 运行后端项目

- 进入后端项目目录data-agent，运行启动脚本`main.py`

  ```
  ...\3.代码\data-agent> uv run -m main
  ```

  

## 1.5. 运行前端项目

- 进入前端项目目录data-agent_frontend，执行启动命令

  ```
  ...\3.代码\data-agent_frontend> npm run dev
  ```

  

## 教育问数模型基线与 LoRA 微调

从仓库根目录执行以下 PowerShell 命令。评测和训练使用独立环境。只评测第三方 API 时，安装评测依赖即可。

```powershell
uv venv --python 3.12 finetune/.venv
$FtPython = 'finetune/.venv/Scripts/python.exe'
$EduQwen3 = 'D:\02_Study\BJ20260810AI\16_尚硅谷大模型技术之大模型原理\2.资料\Qwen3-0.6B'
uv pip install --python $FtPython -r finetune/requirements-eval.txt
```

本地 GPU 评测和微调使用 CUDA 版 PyTorch。以下安装组合对应 Windows 和 RTX 50 系列，可根据本机驱动选择兼容的构建。 [PyTorch 官方安装版本](https://pytorch.org/get-started/previous-versions/)

```powershell
uv pip install --python $FtPython torch==2.8.0 --index-url https://download.pytorch.org/whl/cu128
uv pip install --python $FtPython -r finetune/requirements-train.txt
```

### 先跑基础模型评测

以下命令使用冻结的 SQL 测试集。首次可加 `--limit 2` 并使用单独的输出目录。支持用 `--model` 和 `--base-url` 指定兼容 API，并从 `SILICONFLOW_API_KEY` 环境变量读取凭据。

```powershell
& $FtPython -m finetune.evaluate_baseline --backend api --app-config conf/app_config.yaml --output finetune/runs/siliconflow-test
& $FtPython -m finetune.evaluate_baseline --backend local --model-dir $EduQwen3 --output finetune/runs/qwen3-base-test
```

每次运行写入 `summary.json` 和 `predictions.jsonl`。`canonical_matches` 衡量格式归一后的 SQL 一致性，等价但写法不同的 SQL 可能得到不同文本。启用 `--mysql` 后，脚本用同一个只读快照比较两条查询的结果。需在环境中提供专用只读账号 `EDU_EVAL_MYSQL_USER`、`EDU_EVAL_MYSQL_PASSWORD`，可用 `EDU_EVAL_MYSQL_HOST` 和 `EDU_EVAL_MYSQL_PORT` 覆盖本机地址。使用 `result_matches / result_comparable` 看结果一致性，标准答案为空的用例单独计数。正式比较请用固定测试数据快照。

### 再比较实际召回上下文

采集使用项目本身的环境和上游 LLM、MySQL、Elasticsearch、Qdrant、向量化服务，在 SQL 生成前中断。缓存可能包含库里的字段样例，按业务数据管理。将同一份缓存传给各个待测模型，可比较标准上下文和实际召回的差异。只有确认缓存可外发时，才为远程 API 使用 `--allow-rag-to-api`。

```powershell
.venv/Scripts/python.exe -m finetune.capture_rag_context --output finetune/runs/rag-test.jsonl
& $FtPython -m finetune.evaluate_baseline --backend local --model-dir $EduQwen3 --rag-contexts finetune/runs/rag-test.jsonl --output finetune/runs/qwen3-rag-test
```

### 最后训练并复评 LoRA

`--check-data` 仅使用本地 tokenizer 检查数据切分、监督标签和最大长度。训练默认读取 SQL 训练集并用验证集选 checkpoint。小批试跑可加 `--max-steps 2` 并使用单独的输出目录。

```powershell
& $FtPython -m finetune.train_lora --model-dir $EduQwen3 --check-data
& $FtPython -m finetune.train_lora --model-dir $EduQwen3 --output finetune/runs/qwen3-sql-lora
& $FtPython -m finetune.evaluate_baseline --backend local --model-dir $EduQwen3 --adapter-dir finetune/runs/qwen3-sql-lora/adapter --output finetune/runs/qwen3-lora-test
```

要比较实际查询结果，三个基线命令应使用相同的 `--mysql`、数据切分和上下文。训练记录和 adapter 保存在运行目录内，续训时使用同一参数和输出目录，并传入 `--resume <checkpoint路径>`。结构化澄清和拒绝使用独立的 `--track policy`。其多轮评测给模型提供标注的历史对话，逐回合检查输出协议和分支；人工复核仍需检查澄清问题的内容。

## 1.6. 访问测试

- 浏览器上访问： http://127.0.0.1:5173/
- 搜索相关问题
  - 华北地区销售总额
  - 2025年各地区平均销售额
  - 各个地区iPhone去年卖了多少钱

## 1.7. 运行效果展示

### 1.7.1. 测试一：华北地区销售总额 


![image-20260730163251173](assets\image-20260730163251173.png)

生成的sql:

~~~sql
select sum(`dw2`.`fo`.`order_amount`) AS `GMV`
from `dw2`.`fact_order` `fo`
         join `dw2`.`dim_region` `dr`
where ((`dw2`.`fo`.`region_id` = `dw2`.`dr`.`region_id`) and (`dw2`.`dr`.`region_name` = '华北'))
~~~

### 1.7.2. 测试二：2025年各地区平均销售额

![image-20260730163136970](assets\image-20260730163136970.png)

生成的sql:

~~~sql
SELECT d.region_name, AVG(f.order_amount) AS avg_sales
FROM fact_order f
JOIN dim_region d ON f.region_id = d.region_id
JOIN dim_date dt ON f.date_id = dt.date_id
WHERE dt.year = 2025
GROUP BY d.region_name;
~~~

### 1.7.3. 测试三：各个地区iPhone去年卖了多少钱？

![image-20260731075928928](assets\image-20260731075928928.png)



生成的sql语句：

~~~sql
SELECT
    r.region_name AS 地区,
    SUM(f.order_amount) AS 销售额
FROM fact_order f
JOIN dim_region r ON f.region_id = r.region_id
JOIN dim_product p ON f.product_id = p.product_id
JOIN dim_date d ON f.date_id = d.date_id
WHERE p.product_name LIKE '%iPhone%'
  AND d.date_id BETWEEN 20250101 AND 20251231
GROUP BY r.region_name;
~~~

