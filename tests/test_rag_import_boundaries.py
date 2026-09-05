"""验证精简 CI 的导入边界，同时保留真实离线入口的模型依赖。"""

import os
from pathlib import Path
import subprocess
import sys

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
ISOLATED_CHECK = r'''
from contextlib import nullcontext
import importlib
from importlib.abc import MetaPathFinder
import sys
from types import ModuleType
from unittest.mock import Mock


BLOCKED_PACKAGES = {"sentence_transformers", "torch", "transformers"}


class BlockModelImports(MetaPathFinder):
    """模拟没有模型依赖的环境，避免本机已安装的包掩盖问题。"""

    def find_spec(self, fullname, path=None, target=None):
        """只拦截模型相关包，其他导入继续交给正常加载器。"""
        if fullname.split(".", 1)[0] in BLOCKED_PACKAGES:
            raise ModuleNotFoundError(
                f"无模型依赖测试禁止导入：{fullname}",
                name=fullname,
            )
        return None


sys.meta_path.insert(0, BlockModelImports())
module = importlib.import_module(sys.argv[1])
assert not BLOCKED_PACKAGES.intersection(sys.modules)
assert "SentenceTransformer" not in vars(module)

mode = sys.argv[2]
if mode == "import_only":
    function_names = (
        "sync_knowledge_chunks",
        "retrieve_knowledge_chunks",
        "run_comparison_case",
    )
    for function_name in function_names:
        function = getattr(module, function_name, None)
        if function is not None:
            assert function.__annotations__["embedding_model"] == "SentenceTransformer"

elif mode == "main_requires_model":
    module.get_deepseek_client = Mock(side_effect=AssertionError("不得创建真实客户端"))
    module.SessionLocal = Mock(side_effect=AssertionError("不得创建数据库会话"))
    try:
        module.main()
    except ModuleNotFoundError as error:
        assert error.name == "sentence_transformers"
    else:
        raise AssertionError("真实入口缺少模型库时必须失败，不能静默绕过")
    module.get_deepseek_client.assert_not_called()
    module.SessionLocal.assert_not_called()

elif mode == "main_builds_model":
    embedding_model = object()
    model_module = ModuleType("sentence_transformers")
    model_module.SentenceTransformer = Mock(return_value=embedding_model)
    sys.modules["sentence_transformers"] = model_module

    db_session = object()
    deepseek_client = object()
    case = object()
    observation = object()
    module.COMPARISON_CASES = (case,)
    module.get_deepseek_client = Mock(return_value=deepseek_client)
    module.SessionLocal = Mock(return_value=nullcontext(db_session))
    module.run_comparison_case = Mock(return_value=observation)
    module.print_comparison_observation = Mock()

    module.main()

    model_module.SentenceTransformer.assert_called_once_with(
        module.EMBEDDING_MODEL_NAME,
        device="cpu",
    )
    module.get_deepseek_client.assert_called_once_with()
    module.SessionLocal.assert_called_once_with()
    module.run_comparison_case.assert_called_once_with(
        case=case,
        embedding_model=embedding_model,
        db_session=db_session,
        deepseek_client=deepseek_client,
    )
    module.print_comparison_observation.assert_called_once_with(observation)

else:
    raise AssertionError(f"未知检查模式：{mode}")
'''


def _check_in_fresh_process(module_name: str, mode: str) -> None:
    """用独立模块缓存和公开假配置执行无模型、无外部调用检查。"""
    child_env = os.environ.copy()
    child_env.update(
        DATABASE_URL="postgresql+psycopg://ci:ci@127.0.0.1:1/ci",
        ANALYTICS_READER_DATABASE_URL=(
            "postgresql+psycopg://ci_reader:ci_reader@127.0.0.1:1/ci"
        ),
        DEEPSEEK_API_KEY="fake-key-for-import-tests",
        DEEPSEEK_BASE_URL="http://127.0.0.1:1",
        DEEPSEEK_MODEL="fake-model",
        PYTHONDONTWRITEBYTECODE="1",
    )
    result = subprocess.run(
        [sys.executable, "-B", "-c", ISOLATED_CHECK, module_name, mode],
        cwd=PROJECT_ROOT,
        env=child_env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    "module_name",
    [
        "app.services.knowledge_import_service",
        "app.services.knowledge_retrieval_service",
        "app.rag_comparison_probe",
    ],
)
def test_rag_modules_import_without_model_packages(module_name: str) -> None:
    """三个测试收集入口都不能强迫运行时加载仅供标注的模型依赖。"""
    _check_in_fresh_process(module_name, "import_only")


def test_comparison_main_still_requires_model_package() -> None:
    """真正运行离线入口时，缺少模型库仍应明确失败。"""
    _check_in_fresh_process("app.rag_comparison_probe", "main_requires_model")


def test_comparison_main_builds_and_passes_model_to_existing_pipeline() -> None:
    """以替身核查 main 的延迟导入、模型构造参数和后续传递。"""
    _check_in_fresh_process("app.rag_comparison_probe", "main_builds_model")
