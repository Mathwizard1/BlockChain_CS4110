// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {ReentrancyGuard} from "@openzeppelin/contracts/utils/ReentrancyGuard.sol";
import {EscrowState} from "./EscrowState.sol";
import {EscrowErrors} from "./EscrowErrors.sol";
import {EscrowEvents} from "./EscrowEvents.sol";

contract Escrow is EscrowState, EscrowErrors, EscrowEvents, ReentrancyGuard {
    address public immutable buyer;
    address public immutable seller;
    address public immutable arbiter;

    State public state;

    uint256 public depositedAmount;
    uint256 public outstandingLiability;

    mapping(address => uint256) public claimable;

    bool public buyerCancellationApproved;
    bool public sellerCancellationApproved;

    constructor(address buyer_, address seller_, address arbiter_) {
        if (buyer_ == address(0) || seller_ == address(0) || arbiter_ == address(0)) {
            revert ZeroAddress();
        }

        if (buyer_ == seller_ || buyer_ == arbiter_ || seller_ == arbiter_) {
            revert RoleOverlap();
        }

        buyer = buyer_;
        seller = seller_;
        arbiter = arbiter_;
        state = State.Created;
    }

    function approveCancellation() external {
        if (state != State.Created) {
            revert InvalidState();
        }

        if (msg.sender == buyer) {
            if (buyerCancellationApproved) {
                revert CancellationAlreadyApproved();
            }

            buyerCancellationApproved = true;
            emit CancellationApproved(msg.sender);
        } else if (msg.sender == seller) {
            if (sellerCancellationApproved) {
                revert CancellationAlreadyApproved();
            }

            sellerCancellationApproved = true;
            emit CancellationApproved(msg.sender);
        } else {
            revert Unauthorized();
        }

        if (buyerCancellationApproved && sellerCancellationApproved) {
            state = State.Cancelled;
            emit Cancelled();
        }
    }

    function fund() external payable {
        if (msg.sender != buyer) {
            revert Unauthorized();
        }

        if (state != State.Created) {
            revert InvalidState();
        }

        if (msg.value == 0) {
            revert InvalidFundingAmount();
        }

        if (depositedAmount != 0) {
            revert AlreadyFunded();
        }

        depositedAmount = msg.value;
        outstandingLiability = msg.value;
        state = State.Funded;

        emit Funded(msg.sender, msg.value);
    }

    function release() external {
        if (msg.sender != buyer) {
            revert Unauthorized();
        }

        if (state != State.Funded) {
            revert InvalidState();
        }

        claimable[seller] += depositedAmount;
        state = State.Released;

        emit Released(buyer, seller, depositedAmount);
    }

    function dispute() external {
        if (msg.sender != buyer && msg.sender != seller) {
            revert Unauthorized();
        }

        if (state != State.Funded) {
            revert InvalidState();
        }

        state = State.Disputed;

        emit Disputed(msg.sender);
    }

    function resolveToBuyer() external {
        if (msg.sender != arbiter) {
            revert Unauthorized();
        }

        if (state != State.Disputed) {
            revert InvalidState();
        }

        claimable[buyer] += depositedAmount;
        state = State.ResolvedToBuyer;

        emit Resolved(arbiter, buyer, depositedAmount);
    }

    function resolveToSeller() external {
        if (msg.sender != arbiter) {
            revert Unauthorized();
        }

        if (state != State.Disputed) {
            revert InvalidState();
        }

        claimable[seller] += depositedAmount;
        state = State.ResolvedToSeller;

        emit Resolved(arbiter, seller, depositedAmount);
    }

    function withdraw() external nonReentrant {
        uint256 amount = claimable[msg.sender];

        if (amount == 0) {
            revert NothingToWithdraw();
        }

        claimable[msg.sender] = 0;
        outstandingLiability -= amount;

        (bool success,) = payable(msg.sender).call{value: amount}("");

        if (!success) {
            revert WithdrawalFailed();
        }

        emit Withdrawn(msg.sender, amount);
    }
}