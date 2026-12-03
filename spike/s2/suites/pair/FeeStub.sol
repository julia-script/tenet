// SPDX-License-Identifier: MIT
pragma solidity =0.5.16;
contract FeeStub {
    address public feeTo;
    function setFeeTo(address recipient) external { feeTo = recipient; }
}
