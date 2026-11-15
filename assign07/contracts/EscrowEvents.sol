// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

abstract contract EscrowEvents {
    event Funded(
        address indexed buyer,
        uint256 amount
    );

    event Released(
        address indexed buyer,
        address indexed seller,
        uint256 amount
    );

    event Disputed(
        address indexed initiator
    );

    event Resolved(
        address indexed arbiter,
        address indexed recipient,
        uint256 amount
    );

    event CancellationApproved(
        address indexed participant
    );

    event Cancelled();

    event Withdrawn(
        address indexed recipient,
        uint256 amount
    );
}