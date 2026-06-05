#!/usr/bin/env python3

#
# This file is part of LiteX-Boards.
#
# Copyright (c) 2019-2020 Florent Kermarrec <florent@enjoy-digital.fr>
# Copyright (c) 2022 Oliver Szabo <16oliver16@gmail.com>
# SPDX-License-Identifier: BSD-2-Clause

from migen import *

from litex.gen import *

from litex_boards.platforms import digilent_zybo_z7

from litex.soc.interconnect import axi

from litex.soc.cores.clock import *
from litex.soc.integration.soc_core import *
from litex.soc.integration.builder import *
from litex.soc.cores.led import LedChaser
from litex.soc.integration.soc import SoCRegion

from litex.soc.cores import cpu
from litex.soc.cores.zynq_hp_dma import ZynqHPScratchpadDMA
# CRG ----------------------------------------------------------------------------------------------

class _CRG(LiteXModule):
    def __init__(self, platform, sys_clk_freq, use_ps7_clk=False):
        self.rst    = Signal()
        self.cd_sys = ClockDomain()
        # # #

        if use_ps7_clk:
            self.comb   +=  ClockSignal("sys").eq(ClockSignal("ps7"))
            self.comb   +=  ResetSignal("sys").eq(ResetSignal("ps7") | self.rst)
        else:
            rst_n  = platform.request("user_btn", 0)

            self.pll    =   pll = S7PLL(speedgrade=-1)
            self.comb   +=  pll.reset.eq(self.rst | rst_n)
            pll.register_clkin(platform.request("clk125"), 125e6)
            pll.create_clkout(self.cd_sys, sys_clk_freq)
            platform.add_false_path_constraints(self.cd_sys.clk, pll.clkin) # Ignore sys_clk to pll.clkin path created by SoC's rst.

# BaseSoC ------------------------------------------------------------------------------------------

class BaseSoC(SoCCore):
    def __init__(self, sys_clk_freq=100e6, variant="z7-10", with_ps7=False, with_led_chaser=True, **kwargs):
        platform = digilent_zybo_z7.Platform(variant=variant)
        self.builder    = None
        self.with_ps7   = with_ps7
        # CRG --------------------------------------------------------------------------------------
        use_ps7_clk     = (kwargs.get("cpu_type", None) == "zynq7000")
        self.crg        = _CRG(platform, sys_clk_freq, use_ps7_clk)

        # SoCCore ----------------------------------------------------------------------------------
        if kwargs["uart_name"] == "serial":
            if kwargs.get("uart_name", "serial") == "serial": kwargs["uart_name"] = "usb_uart" # Use USB-UART Pmod on JB.
        if with_ps7:
            kwargs["with_uart"] = False
        if kwargs.get("cpu_type", None) == "zynq7000":
            kwargs["integrated_sram_size"] = 0x0
            kwargs["with_uart"] = False
        SoCCore.__init__(self, platform, sys_clk_freq, ident="LiteX SoC on Zybo Z7/original Zybo", **kwargs)

        if with_ps7:
            self.constants["UART_PS"] = None
        # Zynq7000 Integration ---------------------------------------------------------------------
        if kwargs.get("cpu_type", None) == "zynq7000":
            self.cpu.use_rom = True
            if variant in ["z7-20", "original"]:
                # Get and set the pre-generated .xci FIXME: change location? add it to the repository? Make config
                os.makedirs("xci", exist_ok=True)
                os.system("wget https://github.com/litex-hub/litex-boards/files/8339591/zybo_z7_ps7.txt")
                os.system("mv zybo_z7_ps7.txt xci/zybo_z7_ps7.xci")
                self.cpu.set_ps7_xci("xci/zybo_z7_ps7.xci")
            else:
                self.cpu.set_ps7(name="ps", config = platform.ps7_config)

            #TODO memory size dependend on board variant
            self.bus.add_region("sram", SoCRegion(
                origin = self.cpu.mem_map["sram"],
                size   = 512 * MEGABYTE - self.cpu.mem_map["sram"])
            )
            self.bus.add_region("rom", SoCRegion(
                origin = self.cpu.mem_map["rom"],
                size   = 256 * MEGABYTE // 8,
                linker = True)
            )
            self.constants["CONFIG_CLOCK_FREQUENCY"] = 666666687
            self.bus.add_region("flash", SoCRegion(
                origin = 0xFC00_0000,
                size = 0x4_0000,
                mode = "rwx")
            )

        # PS7 as Slave Integration ---------------------------------------------------------------------
        elif with_ps7:
            if variant in ["z7-20", "original"]:
                cpu_cls = cpu.CPUS["zynq7000"]
                zynq    = cpu_cls(self.platform, "standard") # zynq7000 has no variants
                zynq.set_ps7(name="ps", config = platform.ps7_config)
                # DDR via S_AXI_GP0: GP is natively 32-bit, so it bypasses the
                # HP AFI's 32/64-bit width converter (whose default at reset is
                # 64-bit and is NOT reprogrammed by the PetaLinux BSP ps7_init).
                # The original read-after-write hazard that motivated HP was a
                # red herring -- it was actually AXILite2AXI hardcoding
                # AxCACHE=Bufferable (now fixed in litex/.../axi_full_to_axi_lite.py).
                axi_S_GP0   = zynq.add_axi_gp_slave(clock_domain = self.crg.cd_sys.name)
                axi_S_GP1   = zynq.add_axi_gp_slave(clock_domain = self.crg.cd_sys.name)
                axi_ddr = axi.AXIInterface(data_width=axi_S_GP0.data_width, address_width=axi_S_GP0.address_width, id_width=axi_S_GP0.id_width)
                # Keep the PS-side base >= 1 MB to avoid the PS-reserved low DDR
                # (and the SCU/OCM low-address remap); 1 MB into DDR is valid here.
                map_fct_ddr = lambda sig : sig - 0x4000_0000 + 0x0010_0000
                self.comb += axi_ddr.connect_mapped(axi_S_GP0, map_fct_ddr)
                self.bus.add_slave(
                    name="main_ram",slave=axi_ddr,
                    region=SoCRegion(
                        origin=0x4000_0000,
                        size=0x2000_0000 - 0x0010_0000, # cap within 512 MB PS DDR minus the 1 MB base.
                        mode="rwx"
                    )
                )
                axi_io = axi.AXIInterface(data_width=axi_S_GP1.data_width, address_width=axi_S_GP1.address_width, id_width=axi_S_GP1.id_width)
                # PS peripheral (IOP) register window via S_AXI_GP1. This is MMIO, so the
                # region is uncached (every access must hit the device) and not linked.
                # An uncached region MUST sit inside the CPU IO region: ibex declares
                # io_regions = {0x8000_0000: 0x8000_0000} (i.e. 0x8000_0000..0xFFFF_FFFF),
                # so 0x6000_0000 was rejected ("not in IO region, it must be cached").
                # Place it at the PS-physical base 0xE000_0000 instead: CPU address ==
                # PS physical address, so the remap is identity (plain connect), and the
                # window naturally spans the IOP block (UART0 @ 0xE000_0000, UART1 @ 0xE000_1000).
                self.comb += axi_io.connect(axi_S_GP1)
                self.bus.add_slave(
                    name="ps_io",slave=axi_io,
                    region=SoCRegion(
                        origin=0xE000_0000,
                        size=0x0030_0000,
                        mode="rw",
                        linker=False,
                        cached=False
                    )
                )

                # Scratchpad DMA on S_AXI_HP0 ---------------------------------------------------
                # 64-bit AXI3 burst master between PS DDR (HP0) and an on-chip BRAM scratchpad,
                # to bypass the slow single-beat GP0 CPU path. The scratchpad is exposed as a
                # fast CPU-visible SRAM region (auto 32<->64 wishbone converter); the DMA's CSRs
                # (dma_*) drive bulk PS-DDR<->scratchpad copies. HP0 ACLK = sys clock (no CDC).
                # The HP/AFI is 64-bit at reset and the BSP ps7_init leaves it there, matching
                # this 64-bit master (a 32-bit master would yield 50% data errors).
                scratchpad_size = 32 * 1024
                axi_S_HP0       = zynq.add_axi_hp_slave(clock_domain=self.crg.cd_sys.name)
                self.hpdma      = ZynqHPScratchpadDMA(scratchpad_size=scratchpad_size)
                self.comb      += self.hpdma.axi.connect(axi_S_HP0)
                # Place the scratchpad inside the CPU IO region (>= 0x8000_0000): an uncached
                # region must be in an IO region, and uncached is what we want -- the BRAM is
                # hardware-coherent across its two ports and DMA writes bypass any CPU cache.
                self.bus.add_slave(
                    name="scratchpad", slave=self.hpdma.bus,
                    region=SoCRegion(
                        origin = 0x8000_0000,
                        size   = scratchpad_size,
                        mode   = "rwx",
                        cached = False,
                    )
                )
                # The HP0 master drives *PS-physical* DDR addresses, while the CPU sees PS DDR
                # through the main_ram alias at 0x4000_0000 (map_fct_ddr above maps it to PS
                # 0x0010_0000). Export the physical base so the C driver can translate a CPU
                # main_ram pointer to the physical address the DMA needs:
                #   phys = cpu_addr - MAIN_RAM_BASE + HP_DMA_DDR_PHYS_BASE
                self.add_constant("HP_DMA_DDR_PHYS_BASE", 0x0010_0000)

                self.submodules += zynq
            else:
                #TODO: make config for zybo-z7-10
                raise NotImplementedError

        # Leds -------------------------------------------------------------------------------------
        if with_led_chaser:
            self.leds = LedChaser(
                pads         = platform.request_all("user_led"),
                sys_clk_freq = sys_clk_freq)

    def finalize(self, *args, **kwargs):
        super(BaseSoC, self).finalize(*args, **kwargs)
        if self.cpu_type == "zynq7000":
            libxil_path = os.path.join(self.builder.software_dir, 'libxil')
            os.makedirs(os.path.realpath(libxil_path), exist_ok=True)
            lib = os.path.join(libxil_path, 'embeddedsw')
            if not os.path.exists(lib):
                os.system("git clone --depth 1 --branch xilinx_v2025.1 https://github.com/Xilinx/embeddedsw {}".format(lib))

            os.makedirs(os.path.realpath(self.builder.include_dir), exist_ok=True)
            for header in [
                'XilinxProcessorIPLib/drivers/uartps/src/xuartps_hw.h',
                'lib/bsp/standalone/src/common/xil_types.h',
                'lib/bsp/standalone/src/common/xil_assert.h',
                'lib/bsp/standalone/src/common/xil_io.h',
                'lib/bsp/standalone/src/common/xil_printf.h',
                'lib/bsp/standalone/src/common/xstatus.h',
                'lib/bsp/standalone/src/common/xdebug.h',
                'lib/bsp/standalone/src/arm/cortexa9/xpseudo_asm.h',
                'lib/bsp/standalone/src/arm/cortexa9/xreg_cortexa9.h',
                'lib/bsp/standalone/src/arm/cortexa9/xil_cache.h',
                'lib/bsp/standalone/src/arm/cortexa9/xparameters_ps.h',
                'lib/bsp/standalone/src/arm/cortexa9/xil_errata.h',
                'lib/bsp/standalone/src/arm/cortexa9/xtime_l.h',
                'lib/bsp/standalone/src/arm/common/xil_exception.h',
                'lib/bsp/standalone/src/arm/common/gcc/xpseudo_asm_gcc.h',
            ]:
                shutil.copy(os.path.join(lib, header), self.builder.include_dir)
            write_to_file(os.path.join(self.builder.include_dir, 'bspconfig.h'),
                        '#define FPU_HARD_FLOAT_ABI_ENABLED 1')
            write_to_file(os.path.join(self.builder.include_dir, 'xparameters.h'), '''
#ifndef __XPARAMETERS_H
#define __XPARAMETERS_H

#include "xparameters_ps.h"

#define STDOUT_BASEADDRESS            XPS_UART1_BASEADDR
#define XPAR_PS7_DDR_0_S_AXI_BASEADDR 0x00100000
#define XPAR_PS7_DDR_0_S_AXI_HIGHADDR 0x3FFFFFFF
#endif
''')
        elif self.with_ps7:
            libxil_path = os.path.join(self.builder.software_dir, 'libxil')
            os.makedirs(os.path.realpath(libxil_path), exist_ok=True)
            lib = os.path.join(libxil_path, 'embeddedsw')
            if not os.path.exists(lib):
                os.system("git clone --depth 1 --branch xilinx_v2025.1 https://github.com/Xilinx/embeddedsw {}".format(lib))

            os.makedirs(os.path.realpath(self.builder.include_dir), exist_ok=True)
            for header in [
                'XilinxProcessorIPLib/drivers/uartps/src/xuartps_hw.h',
                'XilinxProcessorIPLib/drivers/uartps/src/xuartps.h',
                'lib/bsp/standalone/src/common/xil_util.h',
                'lib/bsp/standalone/src/common/xil_sutil.h',
                'lib/bsp/standalone/src/common/xil_types.h',
                'lib/bsp/standalone/src/common/xil_assert.h',
                'lib/bsp/standalone/src/common/xil_io.h',
                'lib/bsp/standalone/src/common/xil_printf.h',
                'lib/bsp/standalone/src/common/xplatform_info.h',
                'lib/bsp/standalone/src/common/xstatus.h',
                'lib/bsp/standalone/src/common/xdebug.h'
            ]:
                shutil.copy(os.path.join(lib, header), self.builder.include_dir)
            write_to_file(os.path.join(self.builder.include_dir, 'uart_ps.h'), '''
#ifdef __cplusplus
extern "C" {
#endif

#include "xuartps_hw.h"
#include "system.h"

#define CSR_UART_BASE
#define UART_POLLING

static inline void uart_rxtx_write(char c) {
    XUartPs_WriteReg(STDOUT_BASEADDRESS, XUARTPS_FIFO_OFFSET, (uint32_t) c);
}

static inline uint8_t uart_rxtx_read(void) {
    return XUartPs_ReadReg(STDOUT_BASEADDRESS, XUARTPS_FIFO_OFFSET);
}

static inline uint8_t uart_txfull_read(void) {
    return XUartPs_IsTransmitFull(STDOUT_BASEADDRESS);
}

static inline uint8_t uart_rxempty_read(void) {
    return !XUartPs_IsReceiveData(STDOUT_BASEADDRESS);
}

static inline void uart_ev_pending_write(uint8_t x) { }

static inline uint8_t uart_ev_pending_read(void) {
    return 0;
}

static inline void uart_ev_enable_write(uint8_t x) { }

#ifdef __cplusplus
}
#endif
''')
            write_to_file(os.path.join(self.builder.include_dir, 'xil_cache.h'), '''
#ifndef XIL_CACHE_H
#define XIL_CACHE_H

#include "xil_types.h"
#include "xparameters.h"
#include "system.h"

#ifdef __cplusplus
extern "C" {
#endif


void Xil_DCacheFlush(void);
void Xil_ICacheFlush(void);
void Xil_L2CacheFlush(void);

#ifdef __cplusplus
}
#endif

#endif
''')
            write_to_file(os.path.join(self.builder.include_dir, 'xil_cache.c'), '''
#include "system.h"
void Xil_DCacheFlush(void){
    flush_cpu_dcache();
}

void Xil_ICacheFlush(void) {
    flush_cpu_icache();
}

void Xil_L2CacheFlush(void) {
    flush_l2_cache();
}
''')
            write_to_file(os.path.join(self.builder.include_dir, 'xparameters.h'), '''
#ifndef __XPARAMETERS_H
#define __XPARAMETERS_H
#include "generated/mem.h"
#define STDOUT_BASEADDRESS            PS_IO_BASE + 0x1000
#define STDIN_BASEADDRESS             PS_IO_BASE + 0x1000
#define XPAR_PS7_DDR_0_S_AXI_BASEADDR MAIN_RAM_BASE
#define XPAR_PS7_DDR_0_S_AXI_HIGHADDR MAIN_RAM_BASE + MAIN_RAM_SIZE
#endif
''')
            write_to_file(os.path.join(self.builder.include_dir, 'xpseudo_asm.h'), '''
#ifndef XPSEUDO_ASM_H
#define XPSEUDO_ASM_H

#endif
''')
            write_to_file(os.path.join(self.builder.include_dir, 'bspconfig.h'), '''
#ifndef XPSEUDO_ASM_H
#define XPSEUDO_ASM_H

#endif
''')
# Build --------------------------------------------------------------------------------------------

def main():
    from litex.build.parser import LiteXArgumentParser
    parser = LiteXArgumentParser(platform=digilent_zybo_z7.Platform, description="LiteX SoC on Zybo Z7/original Zybo")
    parser.add_target_argument("--sys-clk-freq", default=125e6, type=float, help="System clock frequency.")
    parser.add_target_argument("--variant",      default="z7-10",           help="Board variant (z7-10, z7-20 or original).")
    parser.add_target_argument("--with-ps7",     action="store_true",       help="Add the PS7 as slave for soft CPUs.")
    args = parser.parse_args()

    soc = BaseSoC(
        sys_clk_freq = args.sys_clk_freq,
        variant      = args.variant,
        with_ps7     = args.with_ps7,
        **soc_core_argdict(args)
    )
    builder = Builder(soc, **builder_argdict(args))
    if args.cpu_type == "zynq7000" or args.with_ps7:
        soc.builder = builder
        builder.add_software_package('libxil')
        builder.add_software_library('libxil')
    if args.build:
        builder.build(**parser.toolchain_argdict)
    if args.load:
        prog = soc.platform.create_programmer()
        prog.load_bitstream(builder.get_bitstream_filename(mode="sram"), device=1)

if __name__ == "__main__":
    main()
