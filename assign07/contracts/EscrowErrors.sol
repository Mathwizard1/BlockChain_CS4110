// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

abstract contract EscrowErrors {
    error ZeroAddress();
    error RoleOverlap();
    error Unauthorized();
    error InvalidState();
    error InvalidFundingAmount();
    error AlreadyFunded();
    error CancellationAlreadyApproved();
    error NothingToWithdraw();
    error WithdrawalFailed();
}