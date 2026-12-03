// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

contract Subject {
    uint256 public previous;
    function exchange(uint256 next) external returns (uint256, uint256) {
        uint256 old = previous;
        previous = next;
        return (old, next);
    }
}
