// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

interface Callee {
    function notify(address sender, bytes calldata data) external;
}
contract Subject {
    uint256 public phase;
    function visit(address to, bytes calldata data) external {
        phase = 1;
        Callee(to).notify(msg.sender, data);
        phase = 2;
    }
}
contract Observer is Callee {
    event Seen(address sender, bytes data, uint256 phase);
    function notify(address sender, bytes calldata data) external {
        uint256 phase = Subject(msg.sender).phase();
        emit Seen(sender, data, phase);
        require(data.length == 0 || data[0] != 0xff, "declined");
    }
}
