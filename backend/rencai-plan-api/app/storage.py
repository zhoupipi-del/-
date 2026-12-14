"""配套材料落盘。

一期单机部署，存服务器目录就够。换对象存储时只改这个文件。
"""

from __future__ import annotations

import os
import re
import secrets
from abc import ABC, abstractmethod
from pathlib import Path

UPLOAD_ROOT = Path(os.getenv("UPLOAD_ROOT", "./uploads")).resolve()
STORAGE_BACKEND = os.getenv("STORAGE_BACKEND", "local").lower()

#: 单个材料的上限。nginx 那层也配了 client_max_body_size，但不能指望它——
#: 后端被直连时（内网调试、换网关）没人拦，整个文件会先读进内存。
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_MB", "30")) * 1024 * 1024

#: 配套材料只可能是这几种。不做白名单的话，传上来的 .html 一旦将来
#: 加了下载接口并被浏览器直接打开，就是一个存储型 XSS。
ALLOWED_SUFFIXES = {".doc", ".docx", ".pdf", ".xls", ".xlsx", ".zip", ".rar", ".7z"}

_UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


class UploadRejected(Exception):
    """文件不合规。调用方转成 422。"""


def check_upload(filename: str, size: int) -> None:
    """落盘前的校验。大小在读完之后才知道，所以这里只做最终确认。"""
    if size > MAX_UPLOAD_BYTES:
        mb = MAX_UPLOAD_BYTES // 1024 // 1024
        raise UploadRejected(f"文件超过 {mb}MB，请压缩后再传")
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        allowed = "、".join(sorted(ALLOWED_SUFFIXES))
        raise UploadRejected(f"只收这些格式：{allowed}（传的是 {suffix or '无扩展名'}）")


def safe_name(name: str) -> str:
    """去掉路径分隔符和控制字符，防止跨目录写。"""
    cleaned = _UNSAFE.sub("", name).strip().lstrip(".")
    return cleaned[:120] or "未命名"


def resolve_stored(storage_path: str) -> Path:
    """把库里记的路径解析成真实路径，并确认它在 UPLOAD_ROOT 里面。

    路径是服务端自己写的，正常不会越界；但读文件这种操作不该依赖"上游
    一定对"——库被污染、以后多一条写入路径，这里就是直接读任意文件。
    一行检查换一个不用再想的问题。
    """
    path = Path(storage_path).resolve()
    try:
        path.relative_to(UPLOAD_ROOT)
    except ValueError as exc:
        raise UploadRejected("文件路径越界") from exc
    return path


def delete_stored(storage_path: str) -> None:
    """删掉磁盘上的材料文件。

    路径越界或文件已不在都当成删过了——调用方正在删库里的记录，
    不该因为磁盘上少个文件就整个失败。
    """
    try:
        resolve_stored(storage_path).unlink(missing_ok=True)
    except (UploadRejected, OSError):
        pass


def save_upload(plan_id: int, filename: str, payload: bytes) -> Path:
    folder = UPLOAD_ROOT / str(plan_id)
    folder.mkdir(parents=True, exist_ok=True)
    # 加随机前缀，避免同名文件互相覆盖
    target = folder / f"{secrets.token_hex(4)}-{safe_name(filename)}"
    target.write_bytes(payload)
    return target


class BaseStorage(ABC):
    """通用对象存储接口基类，便于后续无缝切 MinIO / S3 / OSS / 本地存储。"""

    @abstractmethod
    def save(self, plan_id: int, filename: str, payload: bytes) -> str:
        pass

    @abstractmethod
    def get(self, storage_path: str) -> bytes:
        pass

    @abstractmethod
    def delete(self, storage_path: str) -> None:
        pass


class LocalStorage(BaseStorage):
    def save(self, plan_id: int, filename: str, payload: bytes) -> str:
        return str(save_upload(plan_id, filename, payload))

    def get(self, storage_path: str) -> bytes:
        return resolve_stored(storage_path).read_bytes()

    def delete(self, storage_path: str) -> None:
        delete_stored(storage_path)


class S3CompatibleStorage(BaseStorage):
    """S3 / MinIO / 阿里云OSS 兼容适配器。"""

    def __init__(self) -> None:
        self.endpoint = os.getenv("S3_ENDPOINT_URL")
        self.bucket = os.getenv("S3_BUCKET_NAME", "rencai-plan")
        self.access_key = os.getenv("S3_ACCESS_KEY", "")
        self.secret_key = os.getenv("S3_SECRET_KEY", "")

    def save(self, plan_id: int, filename: str, payload: bytes) -> str:
        # 如配置了 boto3/MinIO 则直传 S3，否则降级回本地落盘
        try:
            import boto3  # type: ignore
            s3 = boto3.client(
                "s3",
                endpoint_url=self.endpoint,
                aws_access_key_id=self.access_key,
                aws_secret_access_key=self.secret_key,
            )
            key = f"plans/{plan_id}/{secrets.token_hex(4)}-{safe_name(filename)}"
            s3.put_object(Bucket=self.bucket, Key=key, Body=payload)
            return f"s3://{self.bucket}/{key}"
        except Exception:
            return str(save_upload(plan_id, filename, payload))

    def get(self, storage_path: str) -> bytes:
        if storage_path.startswith("s3://"):
            import boto3
            s3 = boto3.client(
                "s3",
                endpoint_url=self.endpoint,
                aws_access_key_id=self.access_key,
                aws_secret_access_key=self.secret_key,
            )
            parts = storage_path[5:].split("/", 1)
            bucket, key = parts[0], parts[1]
            obj = s3.get_object(Bucket=bucket, Key=key)
            return obj["Body"].read()
        return resolve_stored(storage_path).read_bytes()

    def delete(self, storage_path: str) -> None:
        if storage_path.startswith("s3://"):
            try:
                import boto3
                s3 = boto3.client(
                    "s3",
                    endpoint_url=self.endpoint,
                    aws_access_key_id=self.access_key,
                    aws_secret_access_key=self.secret_key,
                )
                parts = storage_path[5:].split("/", 1)
                s3.delete_object(Bucket=parts[0], Key=parts[1])
                return
            except Exception:
                pass
        delete_stored(storage_path)


def get_storage() -> BaseStorage:
    if STORAGE_BACKEND in ("s3", "minio", "oss"):
        return S3CompatibleStorage()
    return LocalStorage()

