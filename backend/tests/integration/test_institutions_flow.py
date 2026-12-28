"""GET /institutions: the choices the Account form offers.

What it offers and what creating an Account accepts come from one registry.
The test ties the two ends together through the API, so a bank declared in
one place and forgotten in the other cannot pass.
"""

import pytest
from httpx import AsyncClient

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_every_product_offered_can_be_created(
    auth_client: AsyncClient, account_factory
):
    """A choice the form offers and creation refuses would leave the owner
    with no way to add that Account."""
    # Given the banks and products on offer.
    offered = await auth_client.get("/institutions")
    assert offered.status_code == 200, offered.text
    choices = [
        (bank["institution"], product["name"], currency)
        for bank in offered.json()
        for product in bank["products"]
        for currency in bank["currencies"]
    ]
    assert choices, "nothing is offered"

    # When an account is created with each of them.
    created = [
        await account_factory(
            institution=institution, product=product, currency=currency
        )
        for institution, product, currency in choices
    ]

    # Then every one is accepted as offered.
    assert [
        (account["institution"], account["product"], account["currency"])
        for account in created
    ] == choices


async def test_the_institutions_need_a_signed_in_user(client: AsyncClient):
    """The router declares its own guard, unlike handlers that take the
    user: nothing else would notice it missing."""
    # When a caller with no token asks for the banks.
    response = await client.get("/institutions")

    # Then they are told to sign in.
    assert response.status_code == 401, response.text
