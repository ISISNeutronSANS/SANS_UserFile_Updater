"""Inter-process communication server and client for triggering reductions."""

from sans_auto_calibrate.ipc.client import ReducerClient
from sans_auto_calibrate.ipc.server import ReductionServer

__all__ = ["ReducerClient", "ReductionServer"]
