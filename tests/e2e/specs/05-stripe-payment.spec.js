//// Neoffice — added file (no upstream equivalent).
//// The checkout, all the way to a real Stripe charge.
////
//// The other specs stop at the payment step. These go through it, against
//// Stripe's TEST key (pk_test_…) with Stripe's public test card numbers: no
//// money moves and no real bank is reached, but everything else is real —
//// a Payment Request is created, the card is taken on our payment page, and an
//// order comes out.
////
//// They therefore leave real documents on the target site. See README.md
//// ("What these tests leave behind") for how to clean up.

const {test, expect} = require('@playwright/test');
const {
	signIn,
	emptyCart,
	addToCart,
	readQuotation,
	goToPaymentStep,
	firstBuyableItem,
} = require('../fixtures/shop');
const {CARDS, chooseStripe, payByCard, submitPayment} = require('../fixtures/stripe');
//// One copy of "what became of this quotation", in fixtures/payment.js: the
//// loyalty and gift-card specs read the same answer, and a second copy here
//// would be the one nobody updates.
const {quotationState} = require('../fixtures/payment');

//// A payment goes through Stripe then two server calls: generous, but bounded.
const PAYMENT_TIMEOUT = 90_000;

//// Record what the payment actually did, so a failure says WHY.
////
//// A payment crosses two parties and three steps (create_payment_request, the
//// address of our page, the card at Stripe); when it stalls, "the quotation stayed
//// a draft" names the symptom and nothing else. This attaches the exchange to the report.
function watchPayment(page) {
	const exchanges = [];
	page.on('response', async (r) => {
		if (!/api\.stripe\.com|create_payment_request|create_web_transaction/.test(r.url())) {
			return;
		}
		let body = '';
		try {
			body = (await r.text()).slice(0, 300).replace(/\s+/g, ' ');
		} catch (error) {
			body = '(body unreadable)';
		}
		exchanges.push(`${r.status()} ${r.url().split('?')[0].slice(-45)} → ${body}`);
	});
	page.on('pageerror', (e) => exchanges.push(`JS ERROR: ${String(e).slice(0, 200)}`));
	//// The Stripe form sometimes refuses the click and only says so in the
	//// console ("Payment already in progress, ignoring click"): without this, a
	//// silent refusal looks just like a mute server.
	page.on('console', (m) => {
		const text = m.text();
		if (/payment|paiement|stripe|token|declin|refus/i.test(text)) {
			exchanges.push(`CONSOLE ${m.type()}: ${text.slice(0, 180)}`);
		}
	});
	return exchanges;
}

/** Put exactly one item in the cart, so amounts stay predictable. */
async function minimalCart(page) {
	await emptyCart(page);
	const item = await firstBuyableItem(page);
	if (!item) return null;
	await addToCart(page, item.item_code, 1);
	const quotation = await readQuotation(page);
	return quotation && quotation.doc ? quotation.doc : null;
}

test.describe('Card payment (Stripe, test keys)', () => {
	test.describe.configure({mode: 'serial'});

	test('a signed-in customer pays and their order is created', async ({page}) => {
		test.setTimeout(240_000);
		const exchanges = watchPayment(page);
		await signIn(page);

		const quotation = await minimalCart(page);
		test.skip(!quotation, 'the cart could not be filled');
		const quotationName = quotation.name;

		test.skip(!(await goToPaymentStep(page)), 'no shipping method available');

		await submitPayment(page, await chooseStripe(page));
		await payByCard(page, CARDS.accepted);

		//// Success is read from the server, never from an on-screen message: that
		//// is the only proof an order genuinely exists.
		await expect
			.poll(async () => quotationState(page, quotationName), {
				timeout: PAYMENT_TIMEOUT,
				message: () =>
					'the quotation never became an order. Exchanges:\n' +
					(exchanges.length ? exchanges.join('\n') : '(no payment call observed)'),
			})
			.not.toBe('draft');

		//// And the customer must be taken to their order, not left on the card.
		await expect
			.poll(() => page.url(), {timeout: 30_000, message: 'the customer stays on the payment'})
			.toMatch(/\/thank-you/);
	});

	//// A decline must be SEEN. The worst payment failure is one that leaves the
	//// customer in front of an inert screen, with no idea whether they paid.
	test('a declined card shows a message, creates no order and can be tried again', async ({page}) => {
		test.setTimeout(240_000);
		const exchanges = watchPayment(page);
		await signIn(page);

		const quotation = await minimalCart(page);
		test.skip(!quotation, 'the cart could not be filled');
		const quotationName = quotation.name;

		test.skip(!(await goToPaymentStep(page)), 'no shipping method available');

		await submitPayment(page, await chooseStripe(page));
		await payByCard(page, CARDS.declined);

		const error = page.locator('#npay-error');
		await expect(
			error,
			`card declined with no visible message. Exchanges:\n${exchanges.join('\n') || '(none)'}`
		).toBeVisible({timeout: PAYMENT_TIMEOUT});
		await expect(error).not.toBeEmpty();
		await expect(page.locator('#npay-submit'), 'another card cannot be tried').toBeEnabled();

		//// And above all: nothing must have been ordered.
		expect(
			await quotationState(page, quotationName),
			'an order was created despite the decline'
		).toBe('draft');
		expect(page.url(), 'the customer was taken elsewhere despite the failure').toContain('/stripe/pay');
	});

	test('the payment button cannot be clicked twice', async ({page}) => {
		test.setTimeout(240_000);
		await signIn(page);

		const quotation = await minimalCart(page);
		test.skip(!quotation, 'the cart could not be filled');
		test.skip(!(await goToPaymentStep(page)), 'no shipping method available');

		await submitPayment(page, await chooseStripe(page));
		await payByCard(page, CARDS.accepted);

		//// Double payment = double charge. The button must lock on the very
		//// first click, even before Stripe has responded.
		await expect
			.poll(async () => page.locator('#npay-submit').isDisabled().catch(() => true), {
				timeout: 20_000,
				message: 'the button stays clickable after the first click',
			})
			.toBe(true);
	});
});

test.describe('Terms and conditions', () => {
	test('paying without accepting the terms is refused', async ({page}) => {
		test.setTimeout(240_000);
		await signIn(page);

		const quotation = await minimalCart(page);
		test.skip(!quotation, 'the cart could not be filled');
		const quotationName = quotation.name;
		test.skip(!(await goToPaymentStep(page)), 'no shipping method available');

		const tile = await chooseStripe(page);
		const terms = tile.locator('.terms-acceptance').first();
		test.skip((await terms.count()) === 0, 'no terms box on this site');

		//// The tile must be selected for the terms handler to apply: without
		//// that, unchecking locks nothing and the test fails, wrongly blaming the
		//// app for accepting a payment without accepting the terms.
		if (!(await tile.evaluate((e) => e.classList.contains('selected')))) {
			await tile.click();
			await page.waitForTimeout(2000);
		}
		await terms.uncheck();
		await expect(terms).not.toBeChecked();

		//// The refusal shows up as a LOCKED button, not as a click that fails.
		//// Trying to click here used to fail on "element is disabled" — which is
		//// precisely the expected proof, yet read as a failure.
		const button = tile.locator('.btn-submit-payment:visible').first();
		await expect(button, 'paying is still possible without accepting the terms').toBeDisabled();

		expect(
			await quotationState(page, quotationName),
			'an order was placed without the terms being accepted'
		).toBe('draft');
	});
});
