#!/usr/bin/env python3
# -*- coding: utf-8 -*-

#
# SPDX-License-Identifier: GPL-3.0
#
# GNU Radio Python Flow Graph
# Title: Proteus IQ up/down loopback, 40 MHz, fast update
# Author: Tabor Electronics
# Description: Faster version of iq_updown_demo: 40 MHz bandwidth, short TX block and RX captures, RX filtered and decimated by 3 for display.
# GNU Radio version: 3.10.12.0

from PyQt5 import Qt
from gnuradio import qtgui
from PyQt5 import QtCore
from gnuradio import analog
from gnuradio import blocks
from gnuradio import filter
from gnuradio.filter import firdes
from gnuradio import gr
from gnuradio.fft import window
import sys
import signal
from PyQt5 import Qt
from argparse import ArgumentParser
from gnuradio.eng_arg import eng_float, intx
from gnuradio import eng_notation
from gr_proteus import iq_sink
from gr_proteus import iq_source
import sip
import threading



class proteus_iq_updown_40mhz(gr.top_block, Qt.QWidget):

    def __init__(self, address='169.254.37.253'):
        gr.top_block.__init__(self, "Proteus IQ up/down loopback, 40 MHz, fast update", catch_exceptions=True)
        Qt.QWidget.__init__(self)
        self.setWindowTitle("Proteus IQ up/down loopback, 40 MHz, fast update")
        qtgui.util.check_set_qss()
        try:
            self.setWindowIcon(Qt.QIcon.fromTheme('gnuradio-grc'))
        except BaseException as exc:
            print(f"Qt GUI: Could not set Icon: {str(exc)}", file=sys.stderr)
        self.top_scroll_layout = Qt.QVBoxLayout()
        self.setLayout(self.top_scroll_layout)
        self.top_scroll = Qt.QScrollArea()
        self.top_scroll.setFrameStyle(Qt.QFrame.NoFrame)
        self.top_scroll_layout.addWidget(self.top_scroll)
        self.top_scroll.setWidgetResizable(True)
        self.top_widget = Qt.QWidget()
        self.top_scroll.setWidget(self.top_widget)
        self.top_layout = Qt.QVBoxLayout(self.top_widget)
        self.top_grid_layout = Qt.QGridLayout()
        self.top_layout.addLayout(self.top_grid_layout)

        self.settings = Qt.QSettings("gnuradio/flowgraphs", "proteus_iq_updown_40mhz")

        try:
            geometry = self.settings.value("geometry")
            if geometry:
                self.restoreGeometry(geometry)
        except BaseException as exc:
            print(f"Qt GUI: Could not restore geometry: {str(exc)}", file=sys.stderr)
        self.flowgraph_started = threading.Event()

        ##################################################
        # Parameters
        ##################################################
        self.address = address

        ##################################################
        # Variables
        ##################################################
        self.samp_rate = samp_rate = 562.5e6
        self.block_len = block_len = 8192
        self.tx_cf = tx_cf = 1e9
        self.tone2 = tone2 = round(-15e6 * block_len / samp_rate) * samp_rate / block_len
        self.tone1 = tone1 = round(10e6 * block_len / samp_rate) * samp_rate / block_len
        self.rx_rate = rx_rate = 2.25e9 / 16
        self.rx_dec = rx_dec = 3
        self.rx_cf = rx_cf = 1e9
        self.capture_len = capture_len = 12288
        self.bw = bw = 40e6

        ##################################################
        # Blocks
        ##################################################

        self._tx_cf_range = qtgui.Range(0.5e9, 2.0e9, 1e6, 1e9, 200)
        self._tx_cf_win = qtgui.RangeWidget(self._tx_cf_range, self.set_tx_cf, "TX centre frequency (Hz)", "counter_slider", float, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._tx_cf_win, 0, 0, 1, 1)
        for r in range(0, 1):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 1):
            self.top_grid_layout.setColumnStretch(c, 1)
        self._rx_cf_range = qtgui.Range(0.5e9, 2.0e9, 1e6, 1e9, 200)
        self._rx_cf_win = qtgui.RangeWidget(self._rx_cf_range, self.set_rx_cf, "RX centre frequency (Hz)", "counter_slider", float, QtCore.Qt.Horizontal)
        self.top_grid_layout.addWidget(self._rx_cf_win, 0, 1, 1, 1)
        for r in range(0, 1):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(1, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_waterfall_sink_x_0 = qtgui.waterfall_sink_c(
            1024, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            rx_cf, #fc
            (rx_rate / rx_dec), #bw
            "RX waterfall", #name
            1, #number of inputs
            None # parent
        )
        self.qtgui_waterfall_sink_x_0.set_update_time(0.10)
        self.qtgui_waterfall_sink_x_0.enable_grid(False)
        self.qtgui_waterfall_sink_x_0.enable_axis_labels(True)



        labels = ['', '', '', '', '',
                  '', '', '', '', '']
        colors = [0, 0, 0, 0, 0,
                  0, 0, 0, 0, 0]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
                  1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_waterfall_sink_x_0.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_waterfall_sink_x_0.set_line_label(i, labels[i])
            self.qtgui_waterfall_sink_x_0.set_color_map(i, colors[i])
            self.qtgui_waterfall_sink_x_0.set_line_alpha(i, alphas[i])

        self.qtgui_waterfall_sink_x_0.set_intensity_range(-110, 0)

        self._qtgui_waterfall_sink_x_0_win = sip.wrapinstance(self.qtgui_waterfall_sink_x_0.qwidget(), Qt.QWidget)

        self.top_grid_layout.addWidget(self._qtgui_waterfall_sink_x_0_win, 2, 0, 1, 1)
        for r in range(2, 3):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 1):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_time_sink_x_0 = qtgui.time_sink_c(
            1024, #size
            rx_rate / rx_dec, #samp_rate
            "RX I and Q", #name
            1, #number of inputs
            None # parent
        )
        self.qtgui_time_sink_x_0.set_update_time(0.10)
        self.qtgui_time_sink_x_0.set_y_axis(-0.6, 0.6)

        self.qtgui_time_sink_x_0.set_y_label('Amplitude', "")

        self.qtgui_time_sink_x_0.enable_tags(True)
        self.qtgui_time_sink_x_0.set_trigger_mode(qtgui.TRIG_MODE_FREE, qtgui.TRIG_SLOPE_POS, 0.0, 0, 0, "")
        self.qtgui_time_sink_x_0.enable_autoscale(False)
        self.qtgui_time_sink_x_0.enable_grid(True)
        self.qtgui_time_sink_x_0.enable_axis_labels(True)
        self.qtgui_time_sink_x_0.enable_control_panel(False)
        self.qtgui_time_sink_x_0.enable_stem_plot(False)


        labels = ['Signal 1', 'Signal 2', 'Signal 3', 'Signal 4', 'Signal 5',
            'Signal 6', 'Signal 7', 'Signal 8', 'Signal 9', 'Signal 10']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ['blue', 'red', 'green', 'black', 'cyan',
            'magenta', 'yellow', 'dark red', 'dark green', 'dark blue']
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]
        styles = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        markers = [-1, -1, -1, -1, -1,
            -1, -1, -1, -1, -1]


        for i in range(2):
            if len(labels[i]) == 0:
                if (i % 2 == 0):
                    self.qtgui_time_sink_x_0.set_line_label(i, "Re{{Data {0}}}".format(i/2))
                else:
                    self.qtgui_time_sink_x_0.set_line_label(i, "Im{{Data {0}}}".format(i/2))
            else:
                self.qtgui_time_sink_x_0.set_line_label(i, labels[i])
            self.qtgui_time_sink_x_0.set_line_width(i, widths[i])
            self.qtgui_time_sink_x_0.set_line_color(i, colors[i])
            self.qtgui_time_sink_x_0.set_line_style(i, styles[i])
            self.qtgui_time_sink_x_0.set_line_marker(i, markers[i])
            self.qtgui_time_sink_x_0.set_line_alpha(i, alphas[i])

        self._qtgui_time_sink_x_0_win = sip.wrapinstance(self.qtgui_time_sink_x_0.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_time_sink_x_0_win, 2, 1, 1, 1)
        for r in range(2, 3):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(1, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.qtgui_freq_sink_x_0 = qtgui.freq_sink_c(
            4096, #size
            window.WIN_BLACKMAN_hARRIS, #wintype
            rx_cf, #fc
            (rx_rate / rx_dec), #bw
            "RX spectrum, 40 MHz", #name
            1,
            None # parent
        )
        self.qtgui_freq_sink_x_0.set_update_time(0.10)
        self.qtgui_freq_sink_x_0.set_y_axis((-120), 0)
        self.qtgui_freq_sink_x_0.set_y_label('Relative Gain', 'dB')
        self.qtgui_freq_sink_x_0.set_trigger_mode(qtgui.TRIG_MODE_FREE, 0.0, 0, "")
        self.qtgui_freq_sink_x_0.enable_autoscale(False)
        self.qtgui_freq_sink_x_0.enable_grid(True)
        self.qtgui_freq_sink_x_0.set_fft_average(0.2)
        self.qtgui_freq_sink_x_0.enable_axis_labels(True)
        self.qtgui_freq_sink_x_0.enable_control_panel(False)
        self.qtgui_freq_sink_x_0.set_fft_window_normalized(False)



        labels = ['', '', '', '', '',
            '', '', '', '', '']
        widths = [1, 1, 1, 1, 1,
            1, 1, 1, 1, 1]
        colors = ["blue", "red", "green", "black", "cyan",
            "magenta", "yellow", "dark red", "dark green", "dark blue"]
        alphas = [1.0, 1.0, 1.0, 1.0, 1.0,
            1.0, 1.0, 1.0, 1.0, 1.0]

        for i in range(1):
            if len(labels[i]) == 0:
                self.qtgui_freq_sink_x_0.set_line_label(i, "Data {0}".format(i))
            else:
                self.qtgui_freq_sink_x_0.set_line_label(i, labels[i])
            self.qtgui_freq_sink_x_0.set_line_width(i, widths[i])
            self.qtgui_freq_sink_x_0.set_line_color(i, colors[i])
            self.qtgui_freq_sink_x_0.set_line_alpha(i, alphas[i])

        self._qtgui_freq_sink_x_0_win = sip.wrapinstance(self.qtgui_freq_sink_x_0.qwidget(), Qt.QWidget)
        self.top_grid_layout.addWidget(self._qtgui_freq_sink_x_0_win, 1, 0, 1, 2)
        for r in range(1, 2):
            self.top_grid_layout.setRowStretch(r, 1)
        for c in range(0, 2):
            self.top_grid_layout.setColumnStretch(c, 1)
        self.proteus_iq_source_0 = iq_source(address, 1, rx_cf, 2.25e9, capture_len, "HIGH")
        self.proteus_iq_sink_0 = iq_sink(address, 1, tx_cf, samp_rate, 8, block_len, "once", True)
        self.low_pass_filter_0 = filter.fir_filter_ccf(
            rx_dec,
            firdes.low_pass(
                1,
                rx_rate,
                (bw / 2 + 1e6),
                3e6,
                window.WIN_HAMMING,
                6.76))
        self.blocks_add_xx_0 = blocks.add_vcc(1)
        self.analog_sig_source_x_1 = analog.sig_source_c(samp_rate, analog.GR_COS_WAVE, tone2, 0.25, 0, 0)
        self.analog_sig_source_x_0 = analog.sig_source_c(samp_rate, analog.GR_COS_WAVE, tone1, 0.5, 0, 0)


        ##################################################
        # Connections
        ##################################################
        self.connect((self.analog_sig_source_x_0, 0), (self.blocks_add_xx_0, 0))
        self.connect((self.analog_sig_source_x_1, 0), (self.blocks_add_xx_0, 1))
        self.connect((self.blocks_add_xx_0, 0), (self.proteus_iq_sink_0, 0))
        self.connect((self.low_pass_filter_0, 0), (self.qtgui_freq_sink_x_0, 0))
        self.connect((self.low_pass_filter_0, 0), (self.qtgui_time_sink_x_0, 0))
        self.connect((self.low_pass_filter_0, 0), (self.qtgui_waterfall_sink_x_0, 0))
        self.connect((self.proteus_iq_source_0, 0), (self.low_pass_filter_0, 0))


    def closeEvent(self, event):
        self.settings = Qt.QSettings("gnuradio/flowgraphs", "proteus_iq_updown_40mhz")
        self.settings.setValue("geometry", self.saveGeometry())
        self.stop()
        self.wait()

        event.accept()

    def get_address(self):
        return self.address

    def set_address(self, address):
        self.address = address

    def get_samp_rate(self):
        return self.samp_rate

    def set_samp_rate(self, samp_rate):
        self.samp_rate = samp_rate
        self.set_tone1(round(10e6 * self.block_len / self.samp_rate) * self.samp_rate / self.block_len)
        self.set_tone2(round(-15e6 * self.block_len / self.samp_rate) * self.samp_rate / self.block_len)
        self.analog_sig_source_x_0.set_sampling_freq(self.samp_rate)
        self.analog_sig_source_x_1.set_sampling_freq(self.samp_rate)

    def get_block_len(self):
        return self.block_len

    def set_block_len(self, block_len):
        self.block_len = block_len
        self.set_tone1(round(10e6 * self.block_len / self.samp_rate) * self.samp_rate / self.block_len)
        self.set_tone2(round(-15e6 * self.block_len / self.samp_rate) * self.samp_rate / self.block_len)

    def get_tx_cf(self):
        return self.tx_cf

    def set_tx_cf(self, tx_cf):
        self.tx_cf = tx_cf
        self.proteus_iq_sink_0.set_center_freq(self.tx_cf)

    def get_tone2(self):
        return self.tone2

    def set_tone2(self, tone2):
        self.tone2 = tone2
        self.analog_sig_source_x_1.set_frequency(self.tone2)

    def get_tone1(self):
        return self.tone1

    def set_tone1(self, tone1):
        self.tone1 = tone1
        self.analog_sig_source_x_0.set_frequency(self.tone1)

    def get_rx_rate(self):
        return self.rx_rate

    def set_rx_rate(self, rx_rate):
        self.rx_rate = rx_rate
        self.low_pass_filter_0.set_taps(firdes.low_pass(1, self.rx_rate, (self.bw / 2 + 1e6), 3e6, window.WIN_HAMMING, 6.76))
        self.qtgui_freq_sink_x_0.set_frequency_range(self.rx_cf, (self.rx_rate / self.rx_dec))
        self.qtgui_time_sink_x_0.set_samp_rate(self.rx_rate / self.rx_dec)
        self.qtgui_waterfall_sink_x_0.set_frequency_range(self.rx_cf, (self.rx_rate / self.rx_dec))

    def get_rx_dec(self):
        return self.rx_dec

    def set_rx_dec(self, rx_dec):
        self.rx_dec = rx_dec
        self.qtgui_freq_sink_x_0.set_frequency_range(self.rx_cf, (self.rx_rate / self.rx_dec))
        self.qtgui_time_sink_x_0.set_samp_rate(self.rx_rate / self.rx_dec)
        self.qtgui_waterfall_sink_x_0.set_frequency_range(self.rx_cf, (self.rx_rate / self.rx_dec))

    def get_rx_cf(self):
        return self.rx_cf

    def set_rx_cf(self, rx_cf):
        self.rx_cf = rx_cf
        self.proteus_iq_source_0.set_center_freq(self.rx_cf)
        self.qtgui_freq_sink_x_0.set_frequency_range(self.rx_cf, (self.rx_rate / self.rx_dec))
        self.qtgui_waterfall_sink_x_0.set_frequency_range(self.rx_cf, (self.rx_rate / self.rx_dec))

    def get_capture_len(self):
        return self.capture_len

    def set_capture_len(self, capture_len):
        self.capture_len = capture_len

    def get_bw(self):
        return self.bw

    def set_bw(self, bw):
        self.bw = bw
        self.low_pass_filter_0.set_taps(firdes.low_pass(1, self.rx_rate, (self.bw / 2 + 1e6), 3e6, window.WIN_HAMMING, 6.76))



def argument_parser():
    description = 'Faster version of iq_updown_demo: 40 MHz bandwidth, short TX block and RX captures, RX filtered and decimated by 3 for display.'
    parser = ArgumentParser(description=description)
    parser.add_argument(
        "-a", "--address", dest="address", type=str, default='169.254.37.253',
        help="Set Proteus address [default=%(default)r]")
    return parser


def main(top_block_cls=proteus_iq_updown_40mhz, options=None):
    if options is None:
        options = argument_parser().parse_args()

    qapp = Qt.QApplication(sys.argv)

    tb = top_block_cls(address=options.address)

    tb.start()
    tb.flowgraph_started.set()

    tb.show()

    def sig_handler(sig=None, frame=None):
        tb.stop()
        tb.wait()

        Qt.QApplication.quit()

    signal.signal(signal.SIGINT, sig_handler)
    signal.signal(signal.SIGTERM, sig_handler)

    timer = Qt.QTimer()
    timer.start(500)
    timer.timeout.connect(lambda: None)

    qapp.exec_()

if __name__ == '__main__':
    main()
