"""Startup hooks for the recipe's TabbyAPI process: live ablation and the desktop VRAM limit."""
import os
import sys
from functools import wraps


def install():
    from live import Profile, install_control

    if os.environ.get("EXL3_GRAPHS", "0") != "0":
        raise ValueError("Live ablation requires EXL3_GRAPHS=0")
    name = os.environ["RDNA4_PROFILE"]
    if name == "glimmer":
        import glimmer as adapter
    elif name == "qwen4":
        import qwen4 as adapter
    else:
        raise ValueError(f"Unknown profile {name}")
    target, edit, digest = adapter.load_profile(os.environ["RDNA4_EDIT"])
    init = target.__init__

    @wraps(init)
    def initialize(self, *args, **kwargs):
        init(self, *args, **kwargs)
        profile = Profile(name, digest, os.environ.get("EXL3_ABLATION") == "1")
        adapter.attach(self, edit, profile)
        profile.apply(profile.enabled)
        self._rdna4_profile = profile

    target.__init__ = initialize
    install_control(os.environ["RDNA4_CONTROL"])


def reserve_vram(reserve_mib):
    """Keep this much of the card out of PyTorch's memory pool, including after the model loads."""
    import torch

    set_fraction = torch.cuda.set_per_process_memory_fraction

    @wraps(set_fraction)
    def limited(fraction, device=None):
        total = torch.cuda.get_device_properties(device).total_memory
        return set_fraction(max(0.0, min(fraction, 1 - reserve_mib * 2**20 / total)), device=device)

    # ExLlamaV3 sets a limit while it loads, then resets the fraction to 1.
    torch.cuda.set_per_process_memory_fraction = limited


if sys.argv[0] == "main.py" and os.environ.get("RDNA4_VRAM_RESERVE_MIB"):
    try:
        reserve_vram(int(os.environ["RDNA4_VRAM_RESERVE_MIB"]))
    except Exception as error:
        raise SystemExit(f"Cannot reserve VRAM for the desktop: {error}") from error

if sys.argv[0] == "main.py" and os.environ.get("RDNA4_PROFILE"):
    try:
        install()
    except Exception as error:
        # Python normally ignores errors in sitecustomize. Do not serve the
        # wrong model when a requested profile could not be installed.
        raise SystemExit(f"Cannot enable live ablation: {error}") from error
