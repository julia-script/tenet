// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

contract Subject {
    uint256 public stored;
    function set(uint256 next) external {
        stored = next;
        require(next < 100, "amount exceeds limit");
    }
}
