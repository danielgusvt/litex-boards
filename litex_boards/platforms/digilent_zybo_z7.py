#
# This file is part of LiteX-Boards.
#
# Copyright (c) 2019-2020 Florent Kermarrec <florent@enjoy-digital.fr>
# Copyright (c) 2022 Oliver Szabo <16oliver16@gmail.com>
# SPDX-License-Identifier: BSD-2-Clause

from litex.build.generic_platform import *
from litex.build.xilinx import Xilinx7SeriesPlatform, VivadoProgrammer
from litex.build.generic_programmer import GenericProgrammer

import os
import glob
import tempfile
import subprocess
from xml.etree import ElementTree as ET

# IOs ----------------------------------------------------------------------------------------------

_io = [
    # Leds
    ("user_led", 0, Pins("M14"), IOStandard("LVCMOS33")),
    ("user_led", 1, Pins("M15"), IOStandard("LVCMOS33")),
    ("user_led", 2, Pins("G14"), IOStandard("LVCMOS33")),
    ("user_led", 3, Pins("D18"), IOStandard("LVCMOS33")),

    # Switches
    ("user_sw", 0, Pins("G15"), IOStandard("LVCMOS33")),
    ("user_sw", 1, Pins("P15"), IOStandard("LVCMOS33")),
    ("user_sw", 2, Pins("W13"), IOStandard("LVCMOS33")),
    ("user_sw", 3, Pins("T16"), IOStandard("LVCMOS33")),

    # HDMI Out
    ("hdmi_out", 0,
        Subsignal("clk_p",   Pins("H16"), IOStandard("TMDS_33")),
        Subsignal("clk_n",   Pins("H17"), IOStandard("TMDS_33")),
        Subsignal("data0_p", Pins("D19"), IOStandard("TMDS_33")),
        Subsignal("data0_n", Pins("D20"), IOStandard("TMDS_33")),
        Subsignal("data1_p", Pins("C20"), IOStandard("TMDS_33")),
        Subsignal("data1_n", Pins("B20"), IOStandard("TMDS_33")),
        Subsignal("data2_p", Pins("B19"), IOStandard("TMDS_33")),
        Subsignal("data2_n", Pins("A20"), IOStandard("TMDS_33")),
        Subsignal("scl",     Pins("G17"), IOStandard("LVCMOS33")),
        Subsignal("sda",     Pins("G18"), IOStandard("LVCMOS33")),
        Subsignal("cec",     Pins("E19"), IOStandard("LVCMOS33")),
        Subsignal("hdp",     Pins("E18"), IOStandard("LVCMOS33")),
    ),

    # Serial
    ("serial", 0,
        Subsignal("tx", Pins("T17")),
        Subsignal("rx", Pins("Y17")),
        IOStandard("LVCMOS33")
    ),
]

_io_z7 = [
    # Clk / Rst
    ("clk125", 0, Pins("K17"), IOStandard("LVCMOS33")),

    # Buttons
    ("user_btn", 0, Pins("K18"), IOStandard("LVCMOS33")),
    ("user_btn", 1, Pins("P16"), IOStandard("LVCMOS33")),
    ("user_btn", 2, Pins("K19"), IOStandard("LVCMOS33")),
    ("user_btn", 3, Pins("Y16"), IOStandard("LVCMOS33")),
]

_io_original = [
    # Clk / Rst
    ("clk125", 0, Pins("L16"), IOStandard("LVCMOS33")),

    # Buttons
    ("user_btn", 0, Pins("R18"), IOStandard("LVCMOS33")),
    ("user_btn", 1, Pins("P16"), IOStandard("LVCMOS33")),
    ("user_btn", 2, Pins("V16"), IOStandard("LVCMOS33")),
    ("user_btn", 3, Pins("Y16"), IOStandard("LVCMOS33")),
]

_ps7_io = [
    # PS7
    ("ps7_clk",   0, Pins(1)),
    ("ps7_porb",  0, Pins(1)),
    ("ps7_srstb", 0, Pins(1)),
    ("ps7_mio",   0, Pins(54)),
    ("ps7_ddram", 0,
        Subsignal("addr",    Pins(15)),
        Subsignal("ba",      Pins(3)),
        Subsignal("cas_n",   Pins(1)),
        Subsignal("ck_n",    Pins(1)),
        Subsignal("ck_p",    Pins(1)),
        Subsignal("cke",     Pins(1)),
        Subsignal("cs_n",    Pins(1)),
        Subsignal("dm",      Pins(4)),
        Subsignal("dq",      Pins(32)),
        Subsignal("dqs_n",   Pins(4)),
        Subsignal("dqs_p",   Pins(4)),
        Subsignal("odt",     Pins(1)),
        Subsignal("ras_n",   Pins(1)),
        Subsignal("reset_n", Pins(1)),
        Subsignal("we_n",    Pins(1)),
        Subsignal("vrn",     Pins(1)),
        Subsignal("vrp",     Pins(1)),
    ),
]

_usb_uart_pmod_io = [
    # USB-UART PMOD on JB:
    # - https://store.digilentinc.com/pmod-usbuart-usb-to-uart-interface/
    ("usb_uart", 0,
        Subsignal("tx", Pins("pmodb:0")),
        Subsignal("rx", Pins("pmodb:1")),
        IOStandard("LVCMOS33")
    ),
]

# Connectors ---------------------------------------------------------------------------------------

_connectors = [
    ("pmoda", "N15 L14 K16 K14 N16 L15 J16 J14"), # XADC
    ("pmodc", "V15 W15 T11 T10 W14 Y14 T12 U12"),
    ("pmodd", "T14 T15 P14 R14 U14 U15 V17 V18"),
    ("pmode", "V12 W16 J15 H15 V13 U17 T17 Y17"),
]

_connectors_z7 = [
    ("pmodb", "V8  W8  U7  V7  Y7  Y6  V6  W6")
]

_connectors_original = [
    ("pmodb", "T20  U20  V20  W20  Y18  Y19  W18  W19")
]

ps7_config_variants = {
    "common" : {
        "PCW_FPGA_FCLK0_ENABLE"         : "1",
        "PCW_UART1_BAUD_RATE"           : "115200",
        "PCW_EN_UART1"                  : "1",
        "PCW_UART1_PERIPHERAL_ENABLE"   : "1",
        "PCW_UART1_UART1_IO"            : "MIO 48 .. 49",
        "PCW_PRESET_BANK1_VOLTAGE"      : "LVCMOS 1.8V",
        "PCW_USE_M_AXI_GP0"             : "1",
        "PCW_USE_S_AXI_GP1"             : "1",
        "PCW_USE_S_AXI_GP0"             : "1",
        "PCW_USB0_PERIPHERAL_ENABLE"    : "1",
        "PCW_USB0_USB0_IO"              : "MIO 28 .. 39",
        "PCW_USB0_RESET_ENABLE"         : "1",
        "PCW_USB0_RESET_IO"             : "MIO 46",
        "PCW_EN_USB0"                   : "1"
    },
    "z7" : {
        "PCW_UIPARAM_DDR_PARTNO"        : "MT41K256M16 RE-125"
    },
    "original" : {
        "PCW_UIPARAM_DDR_PARTNO"        : "MT41K128M16 RE-125" # Fallback; overridden by the board-file preset below.
    }
}

def _vivado_board_ddr_config(board_name):
    # The minimal dicts above only name the DDR part. The PS7 DDR PHY also needs
    # the per-byte-lane board-delay / DQS-to-clk skew calibration; without it the
    # generated ps7_init leaves every lane at the default tap and DDR reads are
    # unreliable. Pull the real calibration from the installed Digilent board file.
    vivado = os.environ.get("XILINX_VIVADO")
    if vivado is None:
        raise OSError("XILINX_VIVADO not set: source Vivado settings64.sh so the "
            f"{board_name} board-file DDR preset can be read.")
    presets = sorted(glob.glob(os.path.join(
        vivado, "data", "boards", "board_files", board_name, "*", "preset.xml")))
    if not presets:
        raise FileNotFoundError(
            f"No {board_name} board-file preset.xml under {vivado}/data/boards/board_files.")
    config = {}
    # breakpoint()
    for p in ET.parse(presets[-1]).getroot().iter(): # presets[-1]: newest board revision.
        if p.tag.split("}")[-1] != "user_parameter":
            continue
        name = p.get("name", "")
        if name.startswith(("CONFIG.PCW_DDR_", "CONFIG.PCW_UIPARAM_DDR_")):
            config[name[len("CONFIG."):]] = p.get("value")
    return config

# Zynq xsdb Programmer -----------------------------------------------------------------------------
# On Zynq-7000 the PL fabric (where this LiteX SoC + ibex live) can only reach the
# PS (DDR via GP0, UART via GP1, HP0 DMA) once the PS clocks/DDR/MIO are up AND the
# PS<->PL level shifters are enabled (SLCR LVL_SHFTR_EN @ 0xF8000900, done by
# ps7_post_config). That enable is a PS-side action: the PL cannot open the very
# bridge it would need to reach the PS, so a plain PL-only bitstream load is not
# enough. xsdb performs it over the ARM debug-access port (DAP), independent of the
# PL bridge -- exactly as the manual bring-up does.
#
# This programmer folds the whole validated sequence into a single `--load`:
#   source ps7_init.tcl; connect; targets 1; rst; ps7_init; ps7_post_config;
#   fpga <bitstream>; stop
# It uses the BSP's ps7_init.tcl (full FSBL-grade DDR training), which is preferred
# here over LiteX's Vivado-generated ps7 (see the DDR-freq note in Platform below).
class ZynqXSDBProgrammer(GenericProgrammer):
    needs_bitreverse = False

    def __init__(self,
        ps7_init_tcl = "/mnt/Data/pkg/Zybo/project-spec/hw-description/ps7_init.tcl",
        xsdb         = None,
        target       = 1,
        halt_cpu     = True):
        GenericProgrammer.__init__(self)
        # Env overrides keep the validated paths out of the way but tweakable.
        self.ps7_init_tcl = os.path.expanduser(os.environ.get("PS7_INIT_TCL", ps7_init_tcl))
        self.target       = int(os.environ.get("ZYNQ_XSDB_TARGET", target))
        # Allow skipping the A9 halt (e.g. if you later want the PS running).
        self.halt_cpu     = (os.environ.get("ZYNQ_HALT_CPU", "1" if halt_cpu else "0") != "0")
        self.xsdb         = xsdb or self._find_xsdb()

    @staticmethod
    def _find_xsdb():
        # 1) explicit env, 2) $XILINX_VIVADO/bin, 3) PATH, 4) known local install.
        if os.environ.get("XSDB"):
            return os.environ["XSDB"]
        viv = os.environ.get("XILINX_VIVADO")
        if viv:
            cand = os.path.join(viv, "bin", "xsdb")
            if os.path.exists(cand):
                return cand
        from shutil import which
        found = which("xsdb")
        if found:
            return found
        fallback = "/home/daniel/dev/fpga/vivado22/Vivado/2022.2/bin/xsdb"
        if os.path.exists(fallback):
            return fallback
        raise OSError("xsdb not found: set $XSDB or source a Vivado/Vitis settings64.sh")

    def load_bitstream(self, bitstream_file, target="", device=1):
        if not os.path.exists(self.ps7_init_tcl):
            raise FileNotFoundError(f"ps7_init.tcl not found: {self.ps7_init_tcl} "
                "(set $PS7_INIT_TCL to your BSP hw-description copy)")
        bit = os.path.abspath(bitstream_file)
        lines = [
            "source {{{}}}".format(self.ps7_init_tcl),
            "connect",
            "targets {}".format(self.target),
            "rst",
            "ps7_init",
            "ps7_post_config",
            "fpga {{{}}}".format(bit),
        ]
        if self.halt_cpu:
            lines.append("stop")   # park the A9 so it does not contend for PS DDR.
        lines += ["exit"]
        script = "\n".join(lines) + "\n"
        with tempfile.NamedTemporaryFile("w", suffix=".tcl", delete=False) as f:
            f.write(script)
            script_path = f.name
        try:
            print(f"[ZynqXSDBProgrammer] {self.xsdb} {script_path}\n{script}")
            self.call([self.xsdb, script_path])
        finally:
            os.unlink(script_path)

# Platform -----------------------------------------------------------------------------------------

class Platform(Xilinx7SeriesPlatform):
    default_clk_name   = "clk125"
    default_clk_period = 1e9/125e6

    def __init__(self, variant="z7-20", toolchain="vivado"):
        device = {
            "z7-10": "xc7z010-clg400-1",
            "z7-20": "xc7z020-clg400-1",
            "original": "xc7z010-clg400-1"
        }[variant]
        ps7_config = dict(ps7_config_variants["common"]) # copy: don't mutate the shared module dict.
        ps7_config.update(ps7_config_variants["original" if variant == "original" else "z7"])
        if variant == "original":
            ps7_config.update(_vivado_board_ddr_config("zybo"))
            # Match PetaLinux 2017.4 FSBL on this board: it sets DDR_PLL FBDIV=21
            # -> DDR3-700 (350 MHz DDR clock), NOT the board-file's nominal 525.
            # With FSBL's full training (data-eye / read-gate / write-leveling)
            # the board is rock-solid at 350 MHz (memtester 256 MB x 3 clean).
            # Vivado's standalone ps7_post_config self-cal does not converge
            # cleanly at 525 MHz here, so we match the validated operating point.
            # For maximum fidelity, prefer sourcing the BSP's ps7_init.tcl in
            # xsdb instead of LiteX's generated one (see project memory).
            ps7_config["PCW_UIPARAM_DDR_FREQ_MHZ"]          = "350"
            ps7_config["PCW_UIPARAM_DDR_USE_INTERNAL_VREF"] = "1"

        Xilinx7SeriesPlatform.__init__(self, device, _io, _connectors, toolchain=toolchain)
        self.add_extension(_ps7_io)
        self.add_extension(_usb_uart_pmod_io)
        self.add_extension(_io_original if variant == "original" else _io_z7)
        self.add_connector(_connectors_original if variant == "original" else _connectors_z7)
        self.ps7_config = ps7_config

    def create_programmer(self):
        # Single-command bring-up: ps7_init + post_config + bitstream over xsdb.
        # Set LITEX_PROG=vivado to fall back to a plain PL-only bitstream load.
        if os.environ.get("LITEX_PROG", "xsdb") == "vivado":
            return VivadoProgrammer()
        return ZynqXSDBProgrammer()

    def do_finalize(self, fragment):
        Xilinx7SeriesPlatform.do_finalize(self, fragment)
        self.add_period_constraint(self.lookup_request("clk125", loose=True), 1e9/125e6)
