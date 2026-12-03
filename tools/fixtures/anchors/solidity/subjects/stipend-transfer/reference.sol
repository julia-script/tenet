// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

contract Subject {
    constructor() payable {}
    function pay(address payable to, uint256 amount) external { to.transfer(amount); }
}
contract Accept { receive() external payable {} }
contract Refuse { receive() external payable { revert("declined"); } }
contract Store {
    uint256 private received;
    receive() external payable { received++; }
}
