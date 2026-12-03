// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

contract Subject {
    function sum(bytes calldata data) external pure returns (uint256 total) {
        require(data.length <= 32, "input exceeds 32");
        for (uint256 i; i < data.length; ++i) total += uint8(data[i]);
    }
    function sqrt(uint256 x) external pure returns (uint256) {
        if (x == 0) return 0;
        if (x <= 3) return 1;
        uint256 hi = x;
        uint256 guess = x / 2 + 1;
        for (uint256 step; step < 256; ++step) {
            if (guess >= hi) return hi;
            hi = guess;
            guess = (x / guess + guess) / 2;
        }
        return hi;
    }
}
