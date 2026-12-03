// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

interface LegacyABI {
    function amount(uint256 value) external view returns (uint256);
    function who(address value) external view returns (address);
}
contract Subject {
    // Solidity 0.8.30 reference for WETH9's 0.4.26 static calldata convention.
    // Implement original fixed-word dispatch explicitly to preserve short and tail cases.
    fallback(bytes calldata input) external returns (bytes memory) {
        require(input.length >= 4);
        if (msg.sig == bytes4(keccak256("amount(uint256)"))) {
            uint256 amount;
            assembly { amount := calldataload(4) }
            return abi.encode(amount);
        }
        require(msg.sig == bytes4(keccak256("who(address)")));
        address a;
        assembly { a := and(calldataload(4), 0xffffffffffffffffffffffffffffffffffffffff) }
        return abi.encode(a);
    }
}
