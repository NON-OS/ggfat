"""The chats of one user are closed to the other users of the computer."""
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import throwaway  # noqa: F401  first: it points the server at throwaway folders
import peer

HEAD = "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"


def row(port, to, uid, inode=77, address="127.0.0.1"):
    here, there = (peer._written((address, port))[1], peer._written(("127.0.0.1", to))[1])
    return f"   0: {here} {there} 01 00000000:00000000 00:00000000 00000000 {uid:5} 0 {inode} 1 0 20 4 30 10 -1\n"


class Peer(unittest.TestCase):
    def ours(self, *rows, uid=1000, address="127.0.0.1"):
        with tempfile.TemporaryDirectory() as folder:
            tables = [Path(folder) / name for name in ("tcp", "tcp6")]
            tables[0].write_text(HEAD)
            tables[1].write_text(HEAD + "".join(rows))
            with mock.patch.object(peer, "TABLES", tables), mock.patch.object(peer.os, "getuid", return_value=uid):
                return peer.is_ours((address, 5000), ("127.0.0.1", 47001))

    def test_only_this_user_and_the_administrator_get_in(self):
        for uid, expected in ((1000, True), (0, True), (1001, False)):
            self.assertEqual(self.ours(row(5000, 47001, uid)), expected, uid)

    def test_the_servers_own_end_of_the_connection_does_not_count(self):
        self.assertFalse(self.ours(row(47001, 5000, 1000), row(5000, 47001, 1001)))

    def test_the_port_of_an_open_page_does_not_let_another_user_in(self):
        """Every user can see which port the page uses, and can take the same one from another address of this computer."""
        both = row(5000, 47001, 1000), row(5000, 47001, 1001, address="127.0.0.2")
        for rows in (both, both[::-1]):
            self.assertTrue(self.ours(*rows))
            self.assertFalse(self.ours(*rows, address="127.0.0.2"))

    def test_a_socket_that_was_closed_at_once_does_not_count_as_the_administrators(self):
        self.assertFalse(self.ours(row(5000, 47001, 0, inode=0)))

    def test_without_such_a_list_nobody_is_shut_out(self):
        with mock.patch.object(peer, "TABLES", (Path("/no/such/list"),)):
            self.assertTrue(peer.is_ours(("127.0.0.1", 1), ("127.0.0.1", 2)))

    def test_a_real_connection_of_this_user_is_found(self):
        with socket.create_server(("127.0.0.1", 0)) as server, socket.create_connection(server.getsockname()) as client:
            self.assertTrue(peer.is_ours(client.getsockname(), server.getsockname()))

    def test_a_program_that_uses_ipv6_is_found_too(self):
        try:
            client = socket.socket(socket.AF_INET6)
        except OSError:
            self.skipTest("no IPv6 here")
        with client, socket.create_server(("127.0.0.1", 0)) as server:
            client.connect(("::ffff:127.0.0.1", server.getsockname()[1]))
            self.assertTrue(peer.is_ours(server.accept()[1], server.getsockname()))


if __name__ == "__main__":
    unittest.main()
