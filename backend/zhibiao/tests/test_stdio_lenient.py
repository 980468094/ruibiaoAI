"""application.make_std_streams_lenient 单元测试

回归点：Windows 控制台/管道默认 GBK(cp936)，print 任何 emoji 都会抛
UnicodeEncodeError 并中断整个请求——导出标书曾被
word_template.py 的 print("🔄 开始生成Pandoc参考文档...") 整条链路搞挂。
"""
import io

from django.test import SimpleTestCase

from application import make_std_streams_lenient


def _gbk_stream():
    return io.TextIOWrapper(io.BytesIO(), encoding="gbk")


class TestStdStreamsLenient(SimpleTestCase):
    def test_emoji_raises_on_plain_gbk_stream(self):
        """先证明问题存在：GBK 流写 emoji 会抛"""
        with self.assertRaises(UnicodeEncodeError):
            _gbk_stream().write("🔄 开始生成")

    def test_emoji_replaced_after_patch(self):
        stream = _gbk_stream()
        make_std_streams_lenient([stream])
        stream.write("🔄 开始生成")
        stream.flush()
        self.assertIn("开始生成".encode("gbk"), stream.buffer.getvalue())

    def test_chinese_still_encoded(self):
        """只放宽 errors，不改 encoding：中文照常按 GBK 落盘"""
        stream = _gbk_stream()
        make_std_streams_lenient([stream])
        stream.write("中文正常")
        stream.flush()
        self.assertEqual(stream.buffer.getvalue(), "中文正常".encode("gbk"))

    def test_stream_without_reconfigure_is_skipped(self):
        class Plain:
            def write(self, s):
                return len(s)

        make_std_streams_lenient([Plain()])  # 不应抛异常
