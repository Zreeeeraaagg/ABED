"""Check the disconnect between redis-py pool checkout and its timed write."""
import unittest
from unittest.mock import Mock, AsyncMock
from abed.tracker import CheckedConnection


class WriteAfterClose(unittest.IsolatedAsyncioTestCase):
    async def test_timed_write(self):
        conn = CheckedConnection()
        with self.assertRaises(ConnectionResetError):
            await conn._send_packed_command([b"test"])
        writer = conn._writer = Mock()
        try:
            writer.drain = AsyncMock()
            writer.is_closing.return_value = True
            with self.assertRaises(ConnectionResetError):
                await conn._send_packed_command([b"test"])
            writer.writelines.assert_not_called()
            writer.is_closing.return_value = False
            await conn._send_packed_command([b"test"])
            writer.writelines.assert_called_once_with([b"test"])
            writer.drain.assert_awaited_once()
        finally:
            conn._writer = None
