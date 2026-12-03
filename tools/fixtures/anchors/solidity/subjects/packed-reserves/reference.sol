// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

contract Subject {
    uint112 private left;
    uint112 private right;
    uint32 private time;
    constructor(uint112 a, uint112 b, uint32 c) { left = a; right = b; time = c; }
    function updateLeft(uint112 a) external { left = a; }
    function updateRight(uint112 b) external { right = b; }
    function updateTime(uint32 c) external { time = c; }
    function reserves() external view returns (uint112, uint112, uint32) { return (left, right, time); }
}
