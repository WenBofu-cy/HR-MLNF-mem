#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MLNF-Mem 项目工程配置
"""

from setuptools import setup, find_packages

with open("README.md", "r", encoding="utf-8") as fh:
    long_description = fh.read()

setup(
    name="mlnf-mem",
    version="2.3.0",
    author="文波福",
    description="多级嵌套漏斗记忆与经验中枢 (MLNF-Mem)",
    long_description=long_description,
    long_description_content_type="text/markdown",
    url="https://gitee.com/expanding-research/HR-mlnf-mem",
    packages=find_packages(),
    classifiers=[
        "Development Status :: 4 - Beta",
        "Intended Audience :: Science/Research",
        "License :: CC BY 4.0",
        "Programming Language :: Python :: 3.9",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Topic :: Scientific/Engineering :: Artificial Intelligence",
    ],
    python_requires=">=3.9",
    install_requires=[],
    extras_require={
        "dev": [
            "pytest>=7.0",
            "pytest-cov>=4.0",
        ],
    },
)