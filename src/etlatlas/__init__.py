"""ETLAtlas: corpus and schemas of proprietary SQL dialects and ETL formats for lineage parsers."""
from .core import Case, cases, dialects, features, root, statement_types, tools

__version__ = "0.1.0"
__all__ = ["Case", "cases", "dialects", "features", "root", "statement_types", "tools", "__version__"]
