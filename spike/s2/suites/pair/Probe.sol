// SPDX-License-Identifier: MIT
pragma solidity =0.5.16;

interface PairView {
    function getReserves() external view returns (uint112, uint112, uint32);
}

// A foreign token can report balances independently of the pair's reserves.
contract ProbeAsset {
    mapping(address => uint256) public balanceOf;
    uint8 public reply;
    function report(address who, uint256 amount) external { balanceOf[who] = amount; }
    function setReply(uint8 mode) external { reply = mode; }
    function transfer(address to, uint256 amount) external returns (bool) {
        require(balanceOf[msg.sender] >= amount);
        balanceOf[msg.sender] -= amount;
        balanceOf[to] += amount;
        uint8 mode = reply;
        if (mode == 1) assembly { return(0, 0) }
        if (mode == 2) return false;
        if (mode == 3) assembly { mstore(0, 2) return(0, 32) }
        if (mode == 4) assembly { mstore(0, 1) return(31, 1) }
        return true;
    }
}

contract FlashReceiver {
    ProbeAsset asset;
    address public observedSender;
    bytes32 public observedData;
    uint112 public observedReserve;
    constructor(ProbeAsset token) public { asset = token; }
    function uniswapV2Call(address sender, uint256 out0, uint256, bytes calldata data) external {
        observedSender = sender;
        observedData = keccak256(data);
        (observedReserve,,) = PairView(msg.sender).getReserves();
        // A normal nested sync() must see the still-held pair lock.
        (bool ok, bytes memory reason) = msg.sender.call(abi.encodeWithSignature("sync()"));
        require(!ok && keccak256(reason) == keccak256(abi.encodeWithSignature("Error(string)", "UniswapV2: LOCKED")));
        asset.transfer(msg.sender, out0 + 1);
    }
}
