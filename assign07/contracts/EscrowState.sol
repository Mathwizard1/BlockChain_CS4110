// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

abstract contract EscrowState {
    enum State {
        Created,
        Funded,
        Released,
        Disputed,
        ResolvedToBuyer,
        ResolvedToSeller,
        Cancelled
    }
}