"""Compatibility imports for installations previously named MetaSearch Studio."""

from importlib import import_module
from importlib.abc import Loader, MetaPathFinder
from importlib.util import find_spec, spec_from_loader
import sys

from medaevora_evidence import __version__ as __version__


# Resolve both names to one module so configuration, registries and locks are shared.
class _LegacyModule(Loader):
    def __init__(self, canonical):
        self.canonical = canonical

    def exec_module(self, module):
        sys.modules[module.__name__] = import_module(self.canonical.name)

    def get_code(self, fullname):
        loader = self.canonical.loader
        return (
            loader.get_code(self.canonical.name)
            if hasattr(loader, "get_code")
            else None
        )


class _LegacyNamespace(MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if (
            not fullname.startswith(__name__ + ".")
            or fullname == __name__ + ".__main__"
        ):
            return None
        canonical = find_spec("medaevora_evidence" + fullname[len(__name__) :])
        if canonical is None:
            return None
        return spec_from_loader(
            fullname,
            _LegacyModule(canonical),
            is_package=canonical.submodule_search_locations is not None,
        )


sys.meta_path.insert(0, _LegacyNamespace())
