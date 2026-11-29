"""Fixed lists used by forms, validation and templates."""

CATEGORIES = [
    "Electronics", "Books and Documents", "Identity Cards", "Bags",
    "Wallets", "Keys", "Accessories", "Other",
]

REPORT_TYPES = ["lost", "found"]

ITEM_STATUSES = [
    "Submitted", "Under Review", "Potential Match Found", "Verification Pending",
    "Approved", "Rejected", "Item Returned", "Closed",
]

# Claim statuses
CLAIM_PENDING_FINDER = "Pending Finder Review"
CLAIM_ADMIN_REVIEW = "Under Admin Review"
CLAIM_APPROVED = "Approved"
CLAIM_REJECTED = "Rejected"
CLAIM_RETURNED = "Returned"
CLAIM_WITHDRAWN = "Withdrawn"

# A claim in one of these states is still "alive" (blocks duplicates, blocks closing the item)
ACTIVE_CLAIM_STATUSES = (CLAIM_PENDING_FINDER, CLAIM_ADMIN_REVIEW, CLAIM_APPROVED)

# Item statuses in which the owner may still edit the report
EDITABLE_ITEM_STATUSES = ("Submitted", "Under Review", "Potential Match Found")

# Item statuses in which nobody can start a new claim
UNCLAIMABLE_ITEM_STATUSES = ("Approved", "Item Returned", "Closed", "Rejected")
