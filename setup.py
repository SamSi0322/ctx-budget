"""Setup configuration for ctx-budget."""

from setuptools import setup, find_packages

setup(
    name="ctx-budget",
    version="0.1.0",
    description="AST-based codebase indexer for AI coding agents",
    long_description=open("README.md").read() if __import__("os").path.exists("README.md") else "",
    long_description_content_type="text/markdown",
    author="ctx-budget contributors",
    license="MIT",
    packages=find_packages(),
    python_requires=">=3.10",
    install_requires=[],
    extras_require={
        "tiktoken": ["tiktoken>=0.5.0"],
    },
    entry_points={
        "console_scripts": [
            "ctx-budget=ctx_budget.cli:main",
        ],
    },
    classifiers=[
        "Development Status :: 3 - Alpha",
        "Intended Audience :: Developers",
        "License :: OSI Approved :: MIT License",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "Topic :: Software Development :: Libraries",
    ],
)
