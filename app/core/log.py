# 定制日志输出格式，控制输出级别
# 自动将日志内容保存到日志文件
# 指定日志文件的最大大小，一旦超过自动创建一个新的的文件
# 指定文件的有效期，过了自动删除
# 记录当前日志输出是哪个请求的，记录请求id
import asyncio
import sys
import uuid
from pathlib import Path

from loguru import logger

from app.conf.app_config import app_config
from app.core.context import get_request_id, set_request_id, reset_request_id

# 配置日志格式
log_format = (
    "<red>{time:YYYY-MM-DD HH:mm:ss.SSS}</red> | "  # 绿色显示日志时间（精确到毫秒）
    "<level>{level: <8}</level> | "  # 按级别颜色显示日志级别（左对齐，占8个字符）
    "<magenta>request_id - {extra[req_id]}</magenta> | "  # 品红色显示request_id（从日志extra中获取）
    "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "  # 青色显示日志所在文件、函数、行号
    "<level>{message}</level>"  # 按级别颜色显示日志正文
)

# 移除默认配置
logger.remove()

# 打补丁: 回调函数-》在每个日志输出前执行
def inject_request_id(record):
    # print("-----")
    # 读取当前协程保存的请求id，并注入到record中
    record["extra"]["req_id"] = get_request_id()

logger = logger.patch(inject_request_id)

# 添加控制台输出的配置
if app_config.logging.console.enable:
    logger.add(
        sys.stdout, # 标准输出（控制台）
        level=app_config.logging.console.level, # 输出的级别
        format=log_format
    )

_file_sink_id: int | None = None


def configure_log_file(filename: str) -> None:
    global _file_sink_id
    if _file_sink_id is not None:
        logger.remove(_file_sink_id)
        _file_sink_id = None
    if app_config.logging.file.enable:
        _file_sink_id = logger.add(
            Path(app_config.logging.file.path) / filename,
            level=app_config.logging.file.level,
            format=log_format,
            rotation=app_config.logging.file.rotation,
            retention=app_config.logging.file.retention,
        )


configure_log_file("app.log")

if __name__ == '__main__':
    # def test():
    #     set_request_id(uuid.uuid4())
    #     logger.trace("这是 TRACE 级别的调试信息")  # 不会输出到控制台（控制台是 INFO），但会输出到文件
    #     logger.debug("这是 DEBUG 级别的调试信息")  # 同上
    #     logger.info("服务启动成功")  # 控制台+文件都输出
    #     logger.success("数据同步完成")  # Loguru 独有级别
    #     logger.warning("内存使用率超过 80%")
    #     logger.error("接口调用失败：超时")
    #     logger.critical("数据库连接中断，服务停止")
    # test()

    async def req1():
        logger.info("1---req1() ", get_request_id())  # abc
        token = set_request_id("111")
        await asyncio.sleep(1)
        logger.info("2---req1() ", get_request_id())  # 111
        # other()
        await asyncio.sleep(1)
        reset_request_id(token)
        logger.info("3---req1() ", get_request_id())  # abc

    async def req2():
        await asyncio.sleep(1)
        logger.info("1---req2() ", get_request_id())  # abc
        token = set_request_id("222")
        await asyncio.sleep(2)
        logger.info("2---req2() ", get_request_id())  # 222

    async def test():
        cor1 = req1()
        cor2 = req2()
        await asyncio.gather(cor1, cor2)

    asyncio.run(test())
