"""Controlled token balances and raw transfer replies in the Cancun reference VM."""
from eth_hash.auto import keccak


def selector(signature):
    return keccak(signature.encode())[:4]


def token(balance, reply, refused):
    # balanceOf returns a chosen word; transfer returns/reverts with the exact reply.
    prefix = bytes.fromhex("5f3560e01c63") + selector("balanceOf(address)") + b"\x14"
    tail = b"\x5b\x7f" + balance.to_bytes(32, "big") + bytes.fromhex("5f5260205ff3")
    # The selector branch has a three-byte jump and a ten-byte return/revert arm.
    dest = len(prefix) + 3 + 10
    transfer = bytes([0x60, len(reply), 0x60, dest + len(tail), 0x5f, 0x39,
                      0x60, len(reply), 0x5f, 0xfd if refused else 0xf3])
    return prefix + bytes([0x60, dest, 0x57]) + transfer + tail + reply
