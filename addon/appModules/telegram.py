import appModuleHandler
import importlib.util
import os

_telegramDesktopAddonClass = None
_telegramDesktopAddonLoadAttempted = False


def _load_telegram_desktop_addon_class():
    """The app module of the Telegram Desktop add-on, when it is installed and running.

    Unigram runs from Telegram.exe, so NVDA asks for the "telegram" app module for
    both Unigram and Telegram Desktop, and only one add-on's telegram.py is used.
    When this one is, Telegram Desktop still gets the add-on made for it.

    Security note: this executes telegram.py from the user's own NVDA-managed
    add-on directories (same trust level as any installed add-on). Candidate
    paths must never be extended to network shares or world-writable locations.
    """
    global _telegramDesktopAddonClass, _telegramDesktopAddonLoadAttempted
    if _telegramDesktopAddonLoadAttempted:
        return _telegramDesktopAddonClass
    _telegramDesktopAddonLoadAttempted = True
    import addonHandler
    from logHandler import log
    current_module = os.path.abspath(__file__)
    candidates = []
    try:
        for addon in addonHandler.getRunningAddons():
            try: addon_name = addon.manifest.get("name", "")
            except Exception: addon_name = ""
            if addon_name != "telegramDesktop":
                continue
            for attr in ("path", "_path"):
                addon_path = getattr(addon, attr, "")
                if addon_path:
                    candidates.append(os.path.join(addon_path, "appModules", "telegram.py"))
    except Exception:
        pass
    try:
        import globalVars
        candidates.append(os.path.join(globalVars.appArgs.configPath, "addons", "telegramDesktop", "appModules", "telegram.py"))
    except Exception:
        pass
    for candidate in candidates:
        try:
            candidate = os.path.abspath(candidate)
            if candidate == current_module or not os.path.isfile(candidate):
                continue
            spec = importlib.util.spec_from_file_location("_unigramPlusTelegramDesktopAddon", candidate)
            if not spec or not spec.loader:
                continue
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            _telegramDesktopAddonClass = getattr(module, "AppModule", None)
            if _telegramDesktopAddonClass:
                return _telegramDesktopAddonClass
        except Exception:
            log.debugWarning("Could not load the Telegram Desktop add-on's app module from %r" % candidate, exc_info=True)
    return None


class AppModule(appModuleHandler.AppModule):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        product_name = getattr(self, "productName", "")

        # Check if "Unigram" is part of the product name (e.g., '38833FF26BA1D.UnigramPreview')
        if "Unigram" in product_name:
            try:
                from .unigram import AppModule as UnigramAppModule
                self.__class__ = UnigramAppModule
                UnigramAppModule.__init__(self, *args, **kwargs)
            except ImportError:
                pass
        else:
            telegram_desktop_addon = _load_telegram_desktop_addon_class()
            if telegram_desktop_addon is not None:
                try:
                    self.__class__ = telegram_desktop_addon
                    telegram_desktop_addon.__init__(self, *args, **kwargs)
                    return
                except Exception:
                    from logHandler import log
                    log.debugWarning("The Telegram Desktop add-on's app module failed to start", exc_info=True)
                    self.__class__ = AppModule
            try:
                from .telegramDesctop import AppModule as TelegramDesktopAppModule
                self.__class__ = TelegramDesktopAppModule
                TelegramDesktopAppModule.__init__(self, *args, **kwargs)
            except ImportError:
                pass
