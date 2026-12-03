// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

contract Subject {
    uint256 public completed;
    function pay(address token, address recipient, uint256 amount) external {
        (bool ok, bytes memory data) = token.call(abi.encodeWithSignature("transfer(address,uint256)", recipient, amount));
        require(data.length <= 4096);
        require(ok, "transfer failed");
        if (data.length != 0) {
            require(data.length >= 32);
            uint256 result;
            assembly { result := mload(add(data, 32)) }
            require(result != 0, "transfer failed");
        }
        completed++;
    }
}
contract TokenDouble {
    uint256 mode;
    uint256 private calls;
    constructor(uint256 kind) { mode = kind; }
    function transfer(address, uint256) external returns (bool) {
        calls++;
        uint256 kind = mode;
        if (kind == 0) assembly { return(0, 0) }
        if (kind == 1) return true;
        if (kind == 2) return false;
        if (kind == 3) assembly { mstore(0, 1) return(31, 1) }
        if (kind == 4) assembly { mstore(0, 2) return(0, 32) }
        if (kind == 6) assembly { mstore(0, 1) return(0, 4096) }
        if (kind == 7) assembly { mstore(0, 1) return(0, 4097) }
        revert("declined");
    }
}
