"""
Setup script for RNA-Seq Data Analysis Program
"""

import re
from setuptools import setup, find_packages
from pathlib import Path

ROOT = Path(__file__).parent

# Read README
readme_file = ROOT / "README.md"
long_description = readme_file.read_text(encoding="utf-8") if readme_file.exists() else ""

# 버전은 src/version.py 한 곳에서만 관리한다.
_version_match = re.search(
    r'^__version__\s*=\s*["\']([^"\']+)["\']',
    (ROOT / "src" / "version.py").read_text(encoding="utf-8"),
    re.MULTILINE,
)
if not _version_match:
    raise RuntimeError("Could not read __version__ from src/version.py")
VERSION = _version_match.group(1)

setup(
    name="rna-seq-data-analyzer",
    version=VERSION,
    author="RNA-Seq Analysis Team",
    author_email="your-email@example.com",
    description="A comprehensive tool for RNA-Seq data analysis and visualization",
    long_description=long_description,
    long_description_content_type="text/markdown",
    url="https://github.com/yourusername/rna-seq-data-view",
    packages=find_packages(where="src"),
    package_dir={"": "src"},
    py_modules=["cli", "main", "mcp_server", "version"],
    classifiers=[
        "Development Status :: 4 - Beta",
        "Intended Audience :: Science/Research",
        "Topic :: Scientific/Engineering :: Bio-Informatics",
        "License :: OSI Approved :: MIT License",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Operating System :: OS Independent",
    ],
    python_requires=">=3.10",   # pandas 3.x 요구사항 (PoC F11 실측 2026-09-02)
    install_requires=[
        # GUI(PyQt6)는 의도적으로 여기 없음 — CLI/MCP는 Qt-free 서비스 계층만 쓰므로
        # 기본 설치를 headless(HPC/CI/AI client)에 가볍게 두고, GUI는 extras_require["gui"]
        # 로 opt-in한다 (검증: PyQt6를 import 자체가 안 되게 막은 상태로 cli.py의
        # load/filter/plot/enrichment/expression과 mcp_server.MCPToolService의
        # load_dataset/expression_lookup/list_database까지 전부 실행 확인, 2026-12-05).
        "pandas>=2.0.0",
        "numpy>=1.24.0",
        "openpyxl>=3.1.0",
        "scipy>=1.10.0",
        "matplotlib>=3.7.0",   # CLI/MCP의 headless plot(Agg)에도 쓰임 — GUI 전용 아님
        "seaborn>=0.12.0",
        "matplotlib-venn>=0.11.0",
        "upsetplot>=0.8.0",
        # GO/KEGG Enrichment Engine (plan §8, PoC 확정 2026-09-02)
        "gseapy>=1.1.0",
        "goatools>=1.6.0",
        "statsmodels>=0.14.0,<0.15",  # goatools fdr_bh 전용 — 0.15 sandbox.multicomp.multipletests 제거(P0-3)
        "requests>=2.28.0",
        "mygene>=3.2.0",
        "PyYAML>=6.0",  # CLI recipe files (src/cli.py `run`/`batch`)
    ],
    extras_require={
        "gui": [
            "PyQt6>=6.4.0",
        ],
        "mcp": [
            "mcp>=2.3,<3",
        ],
        "dev": [
            "pytest>=7.3.0",
            "pytest-qt>=4.2.0",
            "black>=23.0.0",
            "flake8>=6.0.0",
            "mypy>=1.3.0",
        ],
    },
    entry_points={
        "console_scripts": [
            "rna-seq-analyzer=main:main",
            "cmg-seqviewer-cli=cli:main",
            "cmg-seqviewer-mcp=mcp_server:main",
        ],
    },
    include_package_data=True,
    zip_safe=False,
)
