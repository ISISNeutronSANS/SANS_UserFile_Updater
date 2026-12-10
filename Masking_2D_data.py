# import mantid algorithms, numpy and matplotlib

from mantid.simpleapi import *

import matplotlib.pyplot as plt

import numpy as np

 

 

####### Preload ZOOM dataset ZOOM00057215 (Quiet Counts 25_5)

MASKING_THRESHOLD_UPPER = 5

ZOOM_WS_NAME_QC = 'ZOOM00057215'

MIN_SPEC = 0

MAX_SPEC = 98303

 

zoom_ws = mtd[ZOOM_WS_NAME_QC]

zoom_ws_int = Integration(InputWorkspace=zoom_ws)

upperQC_masked_ws = MaskDetectorsIf(InputWorkspace=zoom_ws_int, Mode="SelectIf", Operator="GreaterEqual", Value=MASKING_THRESHOLD_UPPER, StartWorkspaceIndex=MIN_SPEC, EndWorkspaceIndex=MAX_SPEC)

 

 

####### Preload ZOOM dataset ZOOM00058130 (RT5 26_1)

MASKING_THRESHOLD_LOWER = 70

ZOOM_WS_NAME_RT5 = 'ZOOM00058130'

MIN_SPEC = 0

MAX_SPEC = 98303

 

zoom_ws = mtd[ZOOM_WS_NAME_RT5]

zoom_ws_int = Integration(InputWorkspace=zoom_ws)

lowerRT5_masked_ws = MaskDetectorsIf(InputWorkspace=zoom_ws_int, Mode="SelectIf", Operator="LessEqual", Value=MASKING_THRESHOLD_LOWER, StartWorkspaceIndex=MIN_SPEC, EndWorkspaceIndex=MAX_SPEC)

 

#both_masked_ws = ?