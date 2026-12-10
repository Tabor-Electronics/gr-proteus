"""Stub of gnuradio.gr: sync_block with item counters and tags."""


class sync_block:
    def __init__(self, name="", in_sig=None, out_sig=None):
        self._name, self.in_sig, self.out_sig = name, in_sig, out_sig
        self._written = 0
        self.tags = []

    def name(self):
        return self._name

    def nitems_written(self, port):
        return self._written

    def add_item_tag(self, port, offset, key, value):
        self.tags.append((offset, key, value))

    def run_work(self, ins, outs):
        """Call work() the way the scheduler would and advance the output counter."""
        n = self.work(ins, outs)
        if outs:
            self._written += n
        return n
