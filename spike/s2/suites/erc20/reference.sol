// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;
import "contracts/token/ERC20/ERC20.sol";

contract ReferenceToken is ERC20 {
    error OwnableUnauthorizedAccount(address account);
    address public immutable owner;
    constructor() ERC20("My Token", "MTKN") { owner = msg.sender; }
    modifier onlyOwner() {
        if (msg.sender != owner) revert OwnableUnauthorizedAccount(msg.sender);
        _;
    }
    function mint(address to, uint256 n) external onlyOwner { _mint(to, n); }
    function burn(address from, uint256 n) external onlyOwner { _burn(from, n); }
}
