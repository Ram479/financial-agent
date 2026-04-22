from setuptools import setup, find_packages

setup(
    name="financial-agent",
    version="1.0.0",
    packages=find_packages(),
    install_requires=[
        "MetaTrader5>=5.0.45",
        "pandas>=2.0.0",
        "pandas-ta>=0.3.14b",
        "numpy>=1.24.0",
        "click>=8.1.0",
        "rich>=13.0.0",
        "pyyaml>=6.0",
        "python-dotenv>=1.0.0",
        "pytz>=2023.3",
    ],
    entry_points={
        "console_scripts": [
            "financial-agent=bin.cli:cli",
        ],
    },
    python_requires=">=3.13",
)
