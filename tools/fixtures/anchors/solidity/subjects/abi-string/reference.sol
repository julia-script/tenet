// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

contract Subject {
    function echo(string calldata text) external pure returns (string memory) { return text; }
}
