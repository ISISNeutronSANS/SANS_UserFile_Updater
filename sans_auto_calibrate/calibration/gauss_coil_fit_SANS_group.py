# Factory to create/register instrument-specific Gaussian coil functions for Mantid.
# Consolidated the three near-identical files into a single factory module that produces
# instrument-specific subclasses dynamically.
# Default I0 and Rg are centralized in _PRESETS.
# You can get classes without registering them (useful for unit tests) via GaussCoilFactory.get_classes("LARMOR")
# or register them with Mantid using GaussCoilFactory.register_all() or GaussCoilFactory.register_instrument("LOQ").
# Produces unique mono & poly IFunction1D subclasses per instrument (LARMOR, LOQ, ZOOM).
# Use GaussCoilFactory.register_all() to register all instrument-specific functions
# or use GaussCoilFactory.get_classes(instrument) to get the two classes for a specific instrument.

try:
    from mantid.api import IFunction1D, FunctionFactory
except ImportError:
    class IFunction1D:  # type: ignore[no-redef]
        """Fallback base class when Mantid is not installed."""
        def __init__(self, *args, **kwargs):
            pass
        def declareParameter(self, *args, **kwargs):
            pass
        def getParameterValue(self, name):
            return 0.0
    FunctionFactory = None  # type: ignore[assignment]

import numpy as np
import math

# instrument presets (defaults differ only in I0 and Rg)
_PRESETS = {
    "LARMOR": {"I0": 55.8, "Rg": 58.8},
    "LOQ":    {"I0": 55.4, "Rg": 57.8},
    "ZOOM":   {"I0": 52.4, "Rg": 59.1},
    "SANS2D":   {"I0": 52.2, "Rg": 58.6},
}

# common defaults
_DEFAULT_BACKGROUND = 0.001
_DEFAULT_MW_BY_MN = 1.03
_DEFAULT_QMIN = 0.009
_DEFAULT_QMAX= 0.15
_DEFAULT_QBIN = 0.002


def _mono_core_from_params(get_param_value, qval):
    Rg = get_param_value("Rg")
    qr = qval * qval * Rg * Rg
    if qr < 0.8:
        C0 = +1.
        C1 = -1. / 3.
        C2 = +1. / 12.
        C3 = -1. / 60.
        C4 = +1. / 360.
        C5 = -1. / 2520.
        C6 = +1. / 20160.
        C7 = -1. / 181440.
        return ((((((C7 * qr + C6) * qr + C5) * qr + C4) * qr + C3) * qr + C2) * qr + C1) * qr + C0
    return 2.0 * (math.exp(-qr) - 1.0 + qr) / (qr * qr)


def _mono_first_derivative_rg(get_param_value, qval):
    Rg = get_param_value("Rg")
    qr = qval * qval * Rg * Rg
    if qr < 0.8:
        C1 = -1. / 3.
        C2 = +2. / 12.
        C3 = -3. / 60.
        C4 = +4. / 360.
        C5 = -5. / 2520.
        C6 = +6. / 20160.
        C7 = -7. / 181440.
        return 2.0 * qval * qval * Rg * ((((((C7 * qr + C6) * qr + C5) * qr + C4) * qr + C3) * qr + C2) * qr + C1)
    return 4.0 * qval * qval * Rg * ((-(qr + 2.0) * math.exp(-qr) - qr + 2.0) / (qr ** 3))


def _poly_core_from_params(get_param_value, Rg, polydispersity, q):
    # Implementation mirrors the original files but uses numpy.expm1 safely
    u = polydispersity - 1.0
    z = q ** 2 * (Rg ** 2 / (1.0 + 2.0 * u))
    if polydispersity == 1.0:
        if q != 0.:
            if z <= 1e-04:
                return 1.0 - z / 3.0 + (z ** 2) / 12.0
            return 2.0 * (np.expm1(-z) + z) / z ** 2
        return 1.0
    else:
        if z > 1e-04:
            return (2.0 * (np.power(1.0 + u * z, -1.0 / u) + z - 1.0) / (1.0 + u)) / z ** 2
        p = [
            (+1 + 5 * u + 6 * u ** 2) / 12.,
            (-1 - 2 * u) / 3.,
            (+1),
        ]
        return np.polyval(p, z)


class GaussCoilFactory:
    """
    Create and (optionally) register instrument-specific mono+poly Gaussian coil fit classes.

    Usage:
      # get the classes:
      mono_cls, poly_cls = GaussCoilFactory.get_classes("LARMOR")

      # instantiate and use like the originals:
      mono_inst = mono_cls()
      poly_inst = poly_cls()

      # register the instrument-specific versions with Mantid (so they appear in the Fits list)
      GaussCoilFactory.register_all()  # registers for all presets
      # or register a single instrument:
      GaussCoilFactory.register_instrument("LOQ")
    """

    @staticmethod
    def _make_mono_class(instr_name, I0_default, Rg_default, background=_DEFAULT_BACKGROUND):
        class_name = f"monoGaussCoil_{instr_name}"

        # define a dynamic class
        class MonoGaussCoilInstr(IFunction1D):
            def category(self):
                return "SANS"

            def init(self):
                self.declareParameter("I0", I0_default, 'I(Q=0)')
                self.declareParameter("Rg", Rg_default, 'Radius of gyration')
                self.declareParameter("Background", background, 'Flat background')

            def _monoGaussCoil_core(self, qval):
                return _mono_core_from_params(self.getParameterValue, qval)

            def _first_derivative_rg(self, qval):
                return _mono_first_derivative_rg(self.getParameterValue, qval)

            def function1D(self, xvals):
                I0 = self.getParameterValue('I0')
                bgd = self.getParameterValue('Background')
                output = np.zeros(len(xvals), dtype=float)
                for i, x in enumerate(xvals):
                    output[i] = I0 * self._monoGaussCoil_core(x) + bgd
                return output

            def functionDeriv1D(self, xvals, jacobian):
                i = 0
                for x in xvals:
                    jacobian.set(i, 0, self._monoGaussCoil_core(x))
                    jacobian.set(i, 1, self._first_derivative_rg(x))
                    jacobian.set(i, 2, 1.0)
                    i += 1

        MonoGaussCoilInstr.__name__ = class_name
        return MonoGaussCoilInstr

    @staticmethod
    def _make_poly_class(instr_name, I0_default, Rg_default, mw_by_mn=_DEFAULT_MW_BY_MN, background=_DEFAULT_BACKGROUND):
        class_name = f"polyGaussCoil_{instr_name}"

        class PolyGaussCoilInstr(IFunction1D):
            def category(self):
                return "SANS"

            def init(self):
                self.declareParameter("I0", I0_default, 'I(Q=0)')
                self.declareParameter("Rg", Rg_default, 'Radius of gyration')
                self.declareParameter("Mw_by_Mn", mw_by_mn, 'polydispersity')
                self.declareParameter("Background", background, 'Flat background')

            def _polyGaussCoil_core(self, Rg, polydispersity, q):
                return _poly_core_from_params(self.getParameterValue, Rg, polydispersity, q)

            def _first_derivative_rg(self, qval):
                I0 = self.getParameterValue('I0')
                Rg = self.getParameterValue('Rg')
                polydispersity = self.getParameterValue('Mw_by_Mn')
                Rg_up = min(Rg * 1.005, Rg + 0.2)
                return I0 * (self._polyGaussCoil_core(Rg_up, polydispersity, qval) - self._polyGaussCoil_core(Rg, polydispersity, qval)) / (Rg_up - Rg)

            def _first_derivative_polydispersity(self, qval):
                I0 = self.getParameterValue('I0')
                Rg = self.getParameterValue('Rg')
                polydispersity = self.getParameterValue('Mw_by_Mn')
                polydispersity_up = min(polydispersity * 1.005, polydispersity + 0.01)
                return I0 * (self._polyGaussCoil_core(Rg, polydispersity_up, qval) - self._polyGaussCoil_core(Rg, polydispersity, qval)) / (polydispersity_up - polydispersity)

            def function1D(self, xvals):
                I0 = self.getParameterValue('I0')
                Rg = self.getParameterValue('Rg')
                polydispersity = self.getParameterValue('Mw_by_Mn')
                bgd = self.getParameterValue('Background')
                output = np.zeros(len(xvals), dtype=float)
                for i, x in enumerate(xvals):
                    output[i] = bgd + I0 * self._polyGaussCoil_core(Rg, polydispersity, x)
                return output

            def functionDeriv1D(self, xvals, jacobian):
                i = 0
                for x in xvals:
                    jacobian.set(i, 0, self._polyGaussCoil_core(self.getParameterValue('Rg'), self.getParameterValue('Mw_by_Mn'), x))
                    jacobian.set(i, 1, self._first_derivative_rg(x))
                    jacobian.set(i, 2, self._first_derivative_polydispersity(x))
                    jacobian.set(i, 3, 1.0)
                    i += 1

        PolyGaussCoilInstr.__name__ = class_name
        return PolyGaussCoilInstr

    @classmethod
    def get_classes(cls, instrument):
        """
        Return (mono_class, poly_class) for instrument.
        instrument: case-insensitive key: "LARMOR", "LOQ", "ZOOM"
        """
        key = instrument.upper()
        if key not in _PRESETS:
            raise KeyError(f"Unknown instrument '{instrument}'. Known: {list(_PRESETS.keys())}")
        preset = _PRESETS[key]
        mono_cls = cls._make_mono_class(key, preset["I0"], preset["Rg"])
        poly_cls = cls._make_poly_class(key, preset["I0"], preset["Rg"])
        return mono_cls, poly_cls

    @classmethod
    def get_defaults(cls, instrument):
        """
        Return canonical defaults for an instrument as a dict:
          {"I0": float, "Rg": float, "Mw_by_Mn": float, "Background": float,
           "fitparams": str, "tieparams": str, "Qmin": float, "Qmax": float, "Qbin": float}


        This avoids direct access to underscored module variables from external callers.
        """
        key = instrument.upper()
        if key not in _PRESETS:
            raise KeyError(f"Unknown instrument '{instrument}'. Known: {list(_PRESETS.keys())}")
        preset = _PRESETS[key]
        I0 = float(preset.get("I0"))
        Rg = float(preset.get("Rg"))
        Mw_by_Mn = float(_DEFAULT_MW_BY_MN)
        Background = float(_DEFAULT_BACKGROUND)
        Qmin = float(_DEFAULT_QMIN)
        Qmax = float(_DEFAULT_QMAX)
        Qbin = float(_DEFAULT_QBIN)
        fitparams = f"I0={I0},Mw_by_Mn={Mw_by_Mn},Background={Background}"
        tieparams = f"Mw_by_Mn={Mw_by_Mn}"
        return {
            "I0": I0,
            "Rg": Rg,
            "Mw_by_Mn": Mw_by_Mn,
            "Background": Background,
            "Qmin": Qmin,
            "Qmax": Qmax,
            "Qbin": Qbin,
            "fitparams": fitparams,
            "tieparams": tieparams,
        }

    @classmethod
    def register_instrument(cls, instrument):
        """
        Dynamically create and register the mono&poly classes for the given instrument with Mantid.
        """
        if FunctionFactory is None:
            raise RuntimeError(
                "Mantid is not available in this Python environment. "
                "Cannot register Gaussian coil functions with Mantid."
            )
        mono_cls, poly_cls = cls.get_classes(instrument)
        FunctionFactory.subscribe(mono_cls)
        FunctionFactory.subscribe(poly_cls)
        try:
            if "polyGaussCoil" not in FunctionFactory.getFunctionNames():
                generic_poly = type("polyGaussCoil", (poly_cls,), {})
                FunctionFactory.subscribe(generic_poly)
        except Exception:
            pass
        return mono_cls, poly_cls

    @classmethod
    def register_all(cls):
        """Register classes for all known presets"""
        registered = {}
        for instr in _PRESETS.keys():
            registered[instr] = cls.register_instrument(instr)
        return registered