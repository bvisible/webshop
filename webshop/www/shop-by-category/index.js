$(() => {
	//// Neoffice — a website page has no __() catalogue: frappe._() here returned the
	//// English string and the toolbar printed "Search a category or a brand" / "Sort by"
	//// / "Default" on a French shop. index.html fills window.product_translations
	//// server-side, the convention every other webshop page follows.
	const t = window.product_translations || {};
	const _t = (text) => t[text] || text;

	//// Neoffice — added: a search box and an A-Z sort over the category/brand cards.
	//// Upstream renders the cards flat, and a shop with 200 brands was unusable
	//// (48e2708353, 2025-03-13). The block is injected after the section title once the
	//// tabs have rendered, because the tabs are built by the theme.
	// Create and move filters
	function createAndMoveFilters() {
		// Create HTML for filters and sorting options
		//// Neoffice — the search placeholder, the sort label and its three options below were
		//// frappe._(), which does not exist on a website page: they printed in English on a
		//// French shop. They read window.product_translations (_t, declared above) instead.
		//// No comment fits closer: they sit inside this template literal (2bafdf34c2 "fix(catalogue):
		//// la page « Catégories et marques » cesse de parler anglais").
		//// Neoffice — pointer: the search placeholder, the sort label and its three
		//// options below (lines with ${_t(...)}) are the translated strings this fix
		//// introduced (2bafdf34c2).
		//// Neoffice — pointer can go no closer: the search placeholder, the sort label
		//// and its three options each sit several lines inside this template literal,
		//// past what a JS comment can reach from outside the string (2bafdf34c2
		//// "fix(catalogue): la page « Catégories et marques » cesse de parler anglais").
		//// Neoffice — pointer can go no closer: the search placeholder, the sort label
		//// and its three options are several lines inside this template literal
		//// (2bafdf34c2).
		//// Neoffice — pointer, tightest legal spot: the input placeholder ("Search a
		//// category or a brand", 6 lines down), the sort label ("Sort by", 11 lines
		//// down) and its three options ("Default", "Alphabetical (A-Z)", "Alphabetical
		//// (Z-A)", 13-15 lines down) all read _t(), not frappe._(), which does not exist
		//// on a website page; none of those lines can carry its own comment, they are
		//// inside the template literal opened right below (2bafdf34c2 "fix(catalogue):
		//// la page « Catégories et marques » cesse de parler anglais").
		const filterHTML = `
			<div class="container mt-3 p-0">
				<div class="category-filter-section">
					<div class="row">
						<div class="col-md-6">
							<div class="category-search">
								<!-- //// Neoffice — placeholder translated via window.product_translations (_t); a website page has no frappe._() (2bafdf34c2 "fix(catalogue): la page « Catégories et marques » cesse de parler anglais") -->
								<input type="text" class="form-control" id="categorySearchInput" placeholder="${_t('Search a category or a brand')}">
							</div>
						</div>
						<div class="col-md-6">
							<div class="sort-options">
								<!-- //// Neoffice — label translated via window.product_translations (_t), same fix as the search placeholder above (2bafdf34c2 "fix(catalogue): la page « Catégories et marques » cesse de parler anglais") -->
								<label for="categorySortSelect">${_t('Sort by')}</label>
								<select class="form-control" id="categorySortSelect">
									<!-- //// Neoffice — the three options below are translated via window.product_translations (_t), same fix as above (2bafdf34c2) -->
									<option value="default">${_t('Default')}</option>
									<option value="asc">${_t('Alphabetical (A-Z)')}</option>
									<option value="desc">${_t('Alphabetical (Z-A)')}</option>
								</select>
							</div>
						</div>
					</div>
				</div>
			</div>
		`;
		
		//// Neoffice — the toolbar used to be inserted after `.section-title`, the <h2>
		//// the tab block printed. That heading repeated the page's own H1 word for word
		//// and is gone; the anchor is now the tab block itself, and the toolbar goes
		//// right above the tabs. Still on an interval, because the block is drawn by the
		//// theme and may arrive late.
		const checkTabsLoaded = setInterval(() => {
			const tabs = $('.category-tabs .nav-tabs').first();
			if (tabs.length > 0) {
				clearInterval(checkTabsLoaded);
				//// Neoffice — "Default" used to re-insert the cards in their CURRENT
				//// order instead of the one the server sent: once sorted A-Z there was
				//// no way back. Snapshot each card's start position right after the
				//// toolbar is injected (56c6de8861 "fix(shop-by-category): « Par défaut »
				//// rend enfin l'ordre de départ").
				tabs.closest('.category-tabs').prepend(filterHTML);
				rememberInitialOrder();
				initFilterEvents();
			}
		}, 100);
	}
	
	//// Neoffice — "Default" promised an order it could not give back: sortCategories
	//// re-inserted the cards in their CURRENT order for that option, so once the visitor
	//// had sorted A-Z there was no way back. Each card remembers where it started.
	function rememberInitialOrder() {
		$('.tab-content .tab-pane').each(function() {
			$(this).find('.category-card').each(function(index) {
				this.dataset.order = index;
			});
		});
	}

	// Initialize filter events
	function initFilterEvents() {
		// Search functionality
		$('#categorySearchInput').on('input', function() {
			const searchTerm = $(this).val().toLowerCase();
			filterCategories(searchTerm);
		});
		
		// Sorting functionality
		$('#categorySortSelect').on('change', function() {
			const sortOption = $(this).val();
			sortCategories(sortOption);
		});
	}
	
	// Activate a specific tab based on a URL parameter
	function activateTabFromURL() {
		const urlParams = new URLSearchParams(window.location.search);
		const tabParam = urlParams.get('tab');
		
		if (tabParam === 'brand' || tabParam === 'marque') {
			// Select the second tab (Marque)
			$('.nav-tabs .nav-link').eq(1).tab('show');
		}
	}
	
	// Call the function on page load
	activateTabFromURL();
	
	// Create and move filters
	createAndMoveFilters();
	
	// Handle clicks on category cards
	$('.category-card').on('click', (e) => {
		let category_type = e.currentTarget.dataset.type;
		//// Neoffice — the URL is built from data-value, not from data-name: a Select
		//// facet's card READS "Occasion" and FILTERS on "Second-hand", and rebuilding the
		//// filter from the label selected nothing. And a card the server already gave a
		//// route to is left to its own link, instead of two navigations racing.
		let category_value = e.currentTarget.dataset.value || e.currentTarget.dataset.name;
		let href = e.currentTarget.querySelector('a.stretched-link')?.getAttribute('href');

		//// Neoffice — see the marker above: a card the server already gave a route to (href set)
		//// is left to its own link, instead of racing it with this rebuilt redirect.
		if (category_type != "item_group" && (!href || href === "#")) {
			let filters = {};
			//// Neoffice — see the marker above: category_value now comes from data-value, so the
			//// rebuilt filter/redirect matches what the catalogue actually filters on.
			filters[category_type] =  [category_value];
			window.location.href = "/all-products?field_filters=" + encodeURIComponent(JSON.stringify(filters));
		}
	});
	//// Neoffice — sorting rebuilds the card list in place and re-applies the search
	//// filter afterwards, so the two controls compose (48e2708353, 2025-03-13).
	
	// Update URL when a tab is manually activated
	$('.nav-tabs .nav-link').on('shown.bs.tab', function (e) {
		const tabIndex = $(this).parent().index();
		const newUrl = new URL(window.location.href);
		
		if (tabIndex === 1) {
			// Tab "Brands"
			newUrl.searchParams.set('tab', 'brand');
		} else {
			// Tab "Item Group" (default)
			newUrl.searchParams.delete('tab');
		}
		//// Neoffice — the open tab stays in the URL (?tab=brand): a reload or a shared link lands on the same tab
		// Update URL without reloading the page
		window.history.pushState({}, '', newUrl);
	});
	
	// Function to filter categories
	function filterCategories(searchTerm) {
		// Get the active tab
		const activeTabIndex = $('.nav-tabs .nav-item .active').parent().index();
		const activeTabContent = $('.tab-content .tab-pane.active');
		//// Neoffice — « roesti » finds « Rösti »: the theme's rule where it is there, the name as typed without it
		const found = window.neoffice?.spellings?.finder(searchTerm) || ((name) => name.toLowerCase().includes(searchTerm));
		
		// Filter cards in the active tab
		activeTabContent.find('.category-card').each(function() {
			//// Neoffice — read data-name, not the card's text: the card now also prints
			//// how many products it holds, and searching "7" would have matched every
			//// category with seven of them.
			//// Neoffice — `found`, above: the name in every way it is written
			if (found((this.dataset.name || '').trim())) {
				$(this).removeClass('hidden-card');
			} else {
				$(this).addClass('hidden-card');
			}
		});
		
		// Display a message if no results
		const visibleCards = activeTabContent.find('.category-card:not(.hidden-card)');
		const noResultsMsg = activeTabContent.find('.no-results-message');
		
		if (visibleCards.length === 0 && searchTerm !== '') {
			if (noResultsMsg.length === 0) {
				//// Neoffice — the message was written in French straight in the source, so it
				//// was both untranslatable and a rule violation (code is English). It goes
				//// through the page's translation table like every other label here.
				const message = _t('No result found for "{0}". Try another search.')
					.replace("{0}", frappe.utils.escape_html(searchTerm));
				//// Neoffice — see the marker above: message is the translated string built there,
				//// no longer the hard-coded French sentence.
				activeTabContent.find('.products-list').append(
					'<div class="col-12 text-center no-results-message"><p>' + message + '</p></div>'
				);
			}
		} else {
			noResultsMsg.remove();
		}
	}
	
	// Function to sort categories
	function sortCategories(sortOption) {
		// Get the active tab
		const activeTabContent = $('.tab-content .tab-pane.active');
		const productsList = activeTabContent.find('.products-list');
		
		// Get all cards
		const cards = productsList.children().toArray();
		
		// Sort cards based on the selected option
		if (sortOption === 'default') {
			//// Neoffice — back to the order the server sent (see rememberInitialOrder).
			cards.sort((a, b) => (Number(a.dataset.order) || 0) - (Number(b.dataset.order) || 0));
		} else {
			cards.sort(function(a, b) {
				//// Neoffice — data-name, for the same reason as the search above.
				const titleA = (a.dataset.name || '').trim().toLowerCase();
				const titleB = (b.dataset.name || '').trim().toLowerCase();
				
				if (sortOption === 'asc') {
					return titleA.localeCompare(titleB, 'fr');
				} else {
					return titleB.localeCompare(titleA, 'fr');
				}
			});
		}
		
		// Reinsert cards in the correct order
		productsList.empty();
		cards.forEach(function(card) {
			productsList.append(card);
		});
		
		// Reapply search filter if necessary
		const searchTerm = $('#categorySearchInput').val().toLowerCase();
		if (searchTerm) {
			filterCategories(searchTerm);
		}
	}
});
