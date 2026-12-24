// Copyright (c) 2021, Frappe Technologies Pvt. Ltd. and contributors
// For license information, please see license.txt

frappe.ui.form.on("Webshop Settings", {
	onload: function (frm) {
		//// Neoffice — the numbering of the quotations is set by the type's own script, in Commera since 2026-12-24;
		//// this file came here from doctype/webshop_settings, and is served by hooks.py (doctype_js).

		frm.set_query('payment_gateway_account', function() {
			//// Neoffice — the price-list query is scoped to selling lists; upstream offers every
			//// price list, including buying ones, which then priced the shop at cost.
			return { 'filters': {
				'payment_channel': ['in', ["Email", "Phone"]]
			 } };
		});
	},
	refresh: function(frm) {
		//// Neoffice — the interactive category order tree: a shop orders its categories by
		//// drag and drop, and the weightages are written back (cdc2a139cf / f1d92302aa,
		//// 2025-12-15).
		// Initialize Category Order Tree
		render_category_order_tree(frm);
		if (frm.doc.enabled) {
			frm.get_field("store_page_docs")
				.$wrapper.removeClass("hide-control")
				.html(
					`<div>${__("Follow these steps to create a landing page for your store")}:
					<a href="https://docs.erpnext.com/docs/user/manual/en/website/store-landing-page"
						style="color: var(--gray-600)">
						docs/store-landing-page
					</a>
				</div>`
				);
		}

		//// Neoffice — added, down to the end of the form script. ▼▼▼ The sitemap buttons
		//// (bb199f2e1f, 2026-01-07), the category tree with its collapse/expand state
		//// (c4b9b135bd, 2025-12-15) and the client-side guard that refuses "Hide Variants"
		//// together with "Enable Attribute Filters" (0c15976673, 2025-11-30). ▲▲▲
		// Add sitemap view button
		frm.add_custom_button(__('View Sitemap'), function() {
			window.open('/sitemap.xml', '_blank'); //// Neoffice — /sitemap.xml is the index since 2026-09-24
		}, __('Sitemap'));
		
		// Update sitemap info with actual domain
		if (frm.fields_dict.sitemap_info) {
			const domain = window.location.origin;
			//// Neoffice — /sitemap.xml IS the index since 2026-09-24 (it listed no product), and
			//// the brands sitemap lists the brand pages since they exist (/brands/<slug>, #691
			//// lot 2). The labels go through __(): this text replaced the translated field
			//// options in English.
			const rows = [
				['sitemap.xml', __('Sitemap index: the address to give search engines')],
				['sitemap_products.xml', __('Products')],
				['sitemap_categories.xml', __('Categories that hold products')],
				['sitemap_brands.xml', __('Brand pages')], //// Neoffice — the brand pages (#691 lot 2)
				['sitemap_pages.xml', __('Pages')],
				['sitemap_blog.xml', __('Blog posts')],
			];
			frm.set_df_property('sitemap_info', 'options',
				`<p>${__('The sitemaps are generated automatically and kept for 6 hours:')}</p>
				<ul>${rows.map(([path, label]) =>
					`<li><a href="${domain}/${path}" target="_blank">${domain}/${path}</a> — ${label}</li>`).join('')}
				</ul>`
			);
		}

		// Add button for calculating frequently bought together
		if (frm.doc.enable_frequently_bought_together && !frm.is_new()) {
			frm.add_custom_button(__('Calculate Frequently Bought Together'), function() {
				frappe.call({
					method: 'calculate_frequently_bought_together_items',
					doc: frm.doc,
					freeze: true,
					freeze_message: __('Calculating frequently bought together items...'),
					callback: function(r) {
						if (r.message && r.message.success) {
							frappe.msgprint(r.message.message);
						} else if (r.message && !r.message.success) {
							frappe.msgprint(r.message.message);
						}
					}
				});
			});
		}

		// Add button for importing gift cards
		if (frm.doc.enable_gift_cards && !frm.is_new()) {
			frm.add_custom_button(__('Import Gift Cards'), function() {
				// Option to download template
				const d = new frappe.ui.Dialog({
					title: __('Import Gift Cards from Excel'),
					fields: [
						{
							fieldtype: 'HTML',
							fieldname: 'instructions',
							options: `
								<p>${__('Upload an Excel file with gift card data.')}</p>
								<p>${__('Required columns: code, value')}</p>
								<p>${__('Optional columns: name, owner, client_email, valid_until')}</p>
							`
						},
						{
							fieldtype: 'Button',
							fieldname: 'download_template',
							label: __('Download Template'),
							click: function() {
								frappe.call({
									method: 'webshop.webshop.utils.import_gift_cards.get_gift_card_import_template',
									callback: function(r) {
										if (r.message) {
											const blob = new Blob([Uint8Array.from(atob(r.message.file_content), c => c.charCodeAt(0))], {
												type: r.message.type
											});
											const url = window.URL.createObjectURL(blob);
											const a = document.createElement('a');
											a.href = url;
											a.download = r.message.filename;
											document.body.appendChild(a);
											a.click();
											window.URL.revokeObjectURL(url);
											document.body.removeChild(a);
										}
									}
								});
							}
						},
						{
							fieldtype: 'Column Break'
						},
						{
							fieldtype: 'Attach',
							fieldname: 'excel_file',
							label: __('Excel File'),
							reqd: 1,
							options: {
								restrictions: {
									allowed_file_types: ['.xlsx', '.xls']
								}
							}
						},
						{
							fieldtype: 'Check',
							fieldname: 'dry_run',
							label: __('Dry Run (Validate Only)'),
							default: 1,
							description: __('Check this to validate data without creating gift cards')
						},
						{
							fieldtype: 'Link',
							fieldname: 'default_customer',
							label: __('Default Customer'),
							options: 'Customer',
							description: __('Customer to use when none is specified or found')
						},
						{
							fieldtype: 'Date',
							fieldname: 'default_validity_date',
							label: __('Default Validity Date'),
							description: __('Default expiry date (uses 2999-12-31 if not set)')
						}
					],
					primary_action_label: __('Import'),
					primary_action: function(values) {
						if (!values.excel_file) {
							frappe.msgprint(__('Please upload an Excel file'));
							return;
						}

						// Read the file
						frappe.dom.freeze(__('Processing file...'));
						
						fetch(values.excel_file)
							.then(response => response.blob())
							.then(blob => {
								const reader = new FileReader();
								reader.onload = function(e) {
									// Convert ArrayBuffer to base64
									const arrayBuffer = e.target.result;
									const bytes = new Uint8Array(arrayBuffer);
									let binary = '';
									bytes.forEach(byte => binary += String.fromCharCode(byte));
									const base64 = window.btoa(binary);
									
									frappe.call({
										method: 'webshop.webshop.utils.import_gift_cards.import_gift_cards_from_excel',
										args: {
											file_content: base64,
											dry_run: values.dry_run,
											default_customer: values.default_customer,
											default_validity_date: values.default_validity_date
										},
										callback: function(r) {
											frappe.dom.unfreeze();
											if (r.message) {
												show_import_results(r.message, values.dry_run);
											}
										},
										error: function() {
											frappe.dom.unfreeze();
										}
									});
								};
								reader.readAsArrayBuffer(blob);
							})
							.catch(error => {
								frappe.dom.unfreeze();
								frappe.msgprint(__('Error reading file: {0}', [error.message]));
							});
					}
				});
				d.show();
			}, __('Gift Cards'));

			// Helper function to show import results
			function show_import_results(results, is_dry_run) {
				let message = `<h4>${is_dry_run ? __('Validation Results') : __('Import Results')}</h4>`;
				message += `<p>${__('Total rows')}: ${results.total}</p>`;
				
				if (results.success && results.success.length > 0) {
					message += `<p style="color: green;">${__('Successful')}: ${results.success.length}</p>`;
					if (!is_dry_run) {
						message += '<details><summary>' + __('Show successful imports') + '</summary><ul>';
						results.success.forEach(item => {
							message += `<li>${__('Row')} ${item.row}: ${item.code} - ${item.amount} ${frm.doc.default_currency || 'CHF'}</li>`;
						});
						message += '</ul></details>';
					}
				}
				
				if (results.errors && results.errors.length > 0) {
					message += `<p style="color: red;">${__('Errors')}: ${results.errors.length}</p>`;
					message += '<details open><summary>' + __('Show errors') + '</summary><ul>';
					results.errors.forEach(item => {
						message += `<li style="color: red;">${__('Row')} ${item.row}: ${item.code} - ${item.error}</li>`;
					});
					message += '</ul></details>';
				}
				
				if (is_dry_run && results.errors.length === 0) {
					message += `<p style="color: green; font-weight: bold;">${__('All data is valid. You can proceed with the actual import.')}</p>`;
				}
				
				frappe.msgprint({
					title: is_dry_run ? __('Validation Complete') : __('Import Complete'),
					message: message,
					indicator: results.errors.length > 0 ? 'red' : 'green'
				});
			}
		}

		frappe.model.with_doctype("Website Item", () => {
			const web_item_meta = frappe.get_meta("Website Item");

			// //// Neoffice — a Select field is offered too when it is a standard filter of the Website Item list
			// //// (the product gender, neoffice-maintenance#3337): the server accepts a Select field as a filter field
			// //// (validate_field_filters), only this list left it out, so a merchant could not choose one.
			const valid_fields = web_item_meta.fields.filter(df =>
				(["Link", "Table MultiSelect"].includes(df.fieldtype) || (df.fieldtype === "Select" && df.in_standard_filter)) && !df.hidden
			).map(df =>
				({ label: df.label, value: df.fieldname })
			);

			frm.get_field("filter_fields").grid.update_docfield_property(
				"fieldname",
				"options",
				valid_fields
			);
		});
	},
	enabled: function (frm) {
		if (frm.doc.enabled === 1) {
			frm.set_value("enable_variants", 1);
		} else {
			frm.set_value("company", "");
			frm.set_value("price_list", "");
			frm.set_value("default_customer_group", "");
			frm.set_value("quotation_series", "");
		}
	//// Neoffice — see the block above.
	},
	enable_checkout_page: function(frm) {
		if (frm.doc.enable_checkout_page) {
			frm.set_value('redirect_on_action', '/cart');
			frm.set_df_property('redirect_on_action', 'read_only', 1);
		} else {
			frm.set_df_property('redirect_on_action', 'read_only', 0);
		}
	},
	maintenance_website: function(frm) {
		if (!frm.doc.maintenance_website && frm.doc.maintenance_webshop) {
			frm.set_value('maintenance_webshop', 0);
			frappe.msgprint(__('Webshop maintenance mode cannot be enabled without website maintenance mode'));
		}
	},
	maintenance_webshop: function(frm) {
		if (frm.doc.maintenance_webshop && !frm.doc.maintenance_website) {
			frm.set_value('maintenance_website', 1);
			frappe.msgprint(__('Website maintenance mode has been automatically enabled'));
		}
	},
	regenerate_sitemap: function(frm) {
		frappe.confirm(
			__('This will clear the sitemap cache and force regeneration. Continue?'),
			function() {
				frm.call({
					method: 'regenerate_sitemap',
					freeze: true,
					freeze_message: __('Clearing sitemap cache...'),
					callback: function(r) {
						if (r.message) {
							frm.reload_doc();
						}
					}
				});
			}
		);
	},
	hide_variants: function(frm) {
		// Hide Variants and Enable Attribute Filters are mutually exclusive
		if (frm.doc.hide_variants && frm.doc.enable_attribute_filters && frm.doc.filter_attributes && frm.doc.filter_attributes.length > 0) {
			frm.set_value('enable_attribute_filters', 0);
			frappe.msgprint({
				title: __('Configuration Conflict'),
				message: __("'Enable Attribute Filters' has been automatically disabled. These two features are mutually exclusive: Attribute filters allow customers to filter by variant attributes (like Size, Color), which requires variants to be visible."),
				indicator: 'orange'
			});
		}
	},
	enable_attribute_filters: function(frm) {
		// Hide Variants and Enable Attribute Filters are mutually exclusive
		if (frm.doc.enable_attribute_filters && frm.doc.hide_variants) {
			frm.set_value('hide_variants', 0);
			frappe.msgprint({
				title: __('Configuration Conflict'),
				message: __("'Hide Variants' has been automatically disabled. These two features are mutually exclusive: Attribute filters allow customers to filter by variant attributes (like Size, Color), which requires variants to be visible."),
				indicator: 'orange'
			});
		}
	}
});

// Category Order Tree Functions
function render_category_order_tree(frm) {
	const wrapper = frm.fields_dict.category_order_html.$wrapper;
	wrapper.empty();

	// Create container
	const container = $(`
		<div class="category-order-container">
			<div class="category-order-toolbar mb-3">
				<button class="btn btn-primary btn-sm btn-save-order" disabled>
					<i class="fa fa-save"></i> ${__('Save Order')}
				</button>
				<button class="btn btn-default btn-sm btn-refresh-tree ml-2">
					<i class="fa fa-refresh"></i> ${__('Refresh')}
				</button>
				<button class="btn btn-default btn-sm btn-collapse-all ml-2">
					<i class="fa fa-compress"></i> ${__('Collapse All')}
				</button>
				<button class="btn btn-default btn-sm btn-expand-all ml-2">
					<i class="fa fa-expand"></i> ${__('Expand All')}
				</button>
				<span class="ml-3 text-muted category-order-help">
					${__('Drag and drop categories to reorder. Higher weightage = displayed first.')}
				</span>
			</div>
			<div class="category-tree-wrapper" style="border: 1px solid var(--border-color); border-radius: 4px; padding: 10px; min-height: 100px; background: var(--fg-color);">
				<div class="category-tree-loading text-center text-muted py-4">
					<i class="fa fa-spinner fa-spin"></i> ${__('Loading categories...')}
				</div>
				<div class="category-tree"></div>
			</div>
		</div>
		<style>
			.category-order-container .category-tree-item {
				padding: 8px 12px;
				margin: 4px 0;
				background: var(--bg-color);
				border: 1px solid var(--border-color);
				border-radius: 4px;
				cursor: move;
				display: flex;
				align-items: center;
				justify-content: space-between;
			}
			.category-order-container .category-tree-item:hover {
				background: var(--hover-bg);
			}
			.category-order-container .category-tree-item.dragging {
				opacity: 0.5;
				border: 2px dashed var(--primary);
			}
			.category-order-container .category-tree-item .item-label {
				flex: 1;
				font-weight: 500;
			}
			.category-order-container .category-tree-item .item-weightage {
				width: 60px;
				text-align: center;
				padding: 2px 6px;
				border: 1px solid var(--border-color);
				border-radius: 3px;
				font-size: 12px;
			}
			.category-order-container .category-tree-item .drag-handle {
				cursor: move;
				color: var(--text-muted);
				margin-right: 10px;
			}
			.category-order-container .category-children {
				margin-left: 25px;
				border-left: 2px solid var(--border-color);
				padding-left: 10px;
			}
			.category-order-container .category-tree-item.is-group .item-label::before {
				content: '📁 ';
			}
			.category-order-container .category-tree-item:not(.is-group) .item-label::before {
				content: '📄 ';
			}
			.category-order-container .category-tree-item .toggle-children {
				cursor: pointer;
				margin-right: 8px;
				color: var(--text-muted);
				font-size: 11px;
				width: 20px;
				text-align: center;
				user-select: none;
				padding: 2px 4px;
				border-radius: 3px;
				transition: background-color 0.2s, color 0.2s;
			}
			.category-order-container .category-tree-item .toggle-children:hover {
				color: var(--primary);
				background: var(--hover-bg);
			}
			.category-order-container .category-children {
				transition: max-height 0.3s ease-out;
				overflow: hidden;
			}
			.category-order-container .category-children.collapsed {
				display: none;
			}
			.category-order-container .category-tree-item.has-children {
				background: var(--subtle-fg);
			}
			.category-order-container .drop-zone {
				min-height: 10px;
				transition: all 0.2s;
			}
			.category-order-container .drop-zone.drag-over {
				background: var(--primary-light);
				min-height: 40px;
				border: 2px dashed var(--primary);
				border-radius: 4px;
			}
		</style>
	`);

	wrapper.append(container);

	// Load the tree
	load_category_tree(wrapper);

	// Bind events
	wrapper.find('.btn-refresh-tree').on('click', function() {
		load_category_tree(wrapper);
	});

	wrapper.find('.btn-save-order').on('click', function() {
		save_category_order(wrapper);
	});

	// Collapse/Expand all buttons
	wrapper.find('.btn-collapse-all').on('click', function() {
		wrapper.find('.category-children').addClass('collapsed');
		wrapper.find('.toggle-children').text('▶');
	});

	wrapper.find('.btn-expand-all').on('click', function() {
		wrapper.find('.category-children').removeClass('collapsed');
		wrapper.find('.toggle-children').text('▼');
	});
}

function load_category_tree(wrapper) {
	const tree_container = wrapper.find('.category-tree');
	const loading = wrapper.find('.category-tree-loading');

	tree_container.empty();
	loading.show();

	frappe.call({
		method: 'webshop.webshop.doctype.webshop_settings.webshop_settings.get_category_tree',
		callback: function(r) {
			loading.hide();
			if (r.message && r.message.length) {
				render_tree_nodes(tree_container, r.message, 0);
				init_drag_and_drop(wrapper);
			} else {
				tree_container.html(`
					<div class="text-center text-muted py-4">
						${__('No categories found. Make sure Item Groups have "Show in Website" enabled.')}
					</div>
				`);
			}
		},
		error: function() {
			loading.hide();
			tree_container.html(`
				<div class="text-center text-danger py-4">
					${__('Error loading categories')}
				</div>
			`);
		}
	});
}

function render_tree_nodes(container, nodes, level) {
	nodes.forEach((node, index) => {
		// Calculate weightage based on position (higher position = higher weightage)
		const baseWeightage = (nodes.length - index) * 10;
		const hasChildren = node.children && node.children.length > 0;
		//// Neoffice — an Item Group's name may hold a quote (only < and > are forbidden): raw in these attributes
		//// it ran in the session of whoever opened this form, as Administrator too. item.data('name') reads the
		//// original back.
		const name = frappe.utils.escape_html(node.name);

		//// Neoffice — name, see above.
		const item = $(`
			<div class="category-tree-item ${node.is_group ? 'is-group' : ''} ${hasChildren ? 'has-children' : ''}"
				 data-name="${name}"
				 data-level="${level}"
				 data-weightage="${node.weightage || baseWeightage}"
				 draggable="true">
				<span class="drag-handle">☰</span>
				${hasChildren ? '<span class="toggle-children">▼</span>' : '<span class="toggle-placeholder" style="width: 24px; display: inline-block;"></span>'}
				<!-- //// Neoffice — text, see above -->
				<span class="item-label">${frappe.utils.escape_html(node.label)}</span>
				<input type="number" class="item-weightage" value="${node.weightage || baseWeightage}"
					   title="${__('Weightage - higher values appear first')}" />
			</div>
		`);

		container.append(item);

		// Render children if any
		if (hasChildren) {
			//// Neoffice — name, see above.
			const children_container = $('<div class="category-children" data-parent="' + name + '"></div>');
			container.append(children_container);
			render_tree_nodes(children_container, node.children, level + 1);
		}
	});
}

function init_drag_and_drop(wrapper) {
	const items = wrapper.find('.category-tree-item');

	items.each(function() {
		const item = $(this);

		item.on('dragstart', function(e) {
			e.originalEvent.dataTransfer.setData('text/plain', item.data('name'));
			item.addClass('dragging');
			wrapper.find('.category-tree-item').not(item).addClass('drop-zone');
		});

		item.on('dragend', function(e) {
			item.removeClass('dragging');
			wrapper.find('.category-tree-item').removeClass('drop-zone drag-over');
			update_weightages(wrapper);
		});

		item.on('dragover', function(e) {
			e.preventDefault();
			const dragging = wrapper.find('.dragging');
			const target = $(this);

			// Only allow drop on same level
			if (dragging.data('level') === target.data('level') && !target.hasClass('dragging')) {
				target.addClass('drag-over');
			}
		});

		item.on('dragleave', function(e) {
			$(this).removeClass('drag-over');
		});

		item.on('drop', function(e) {
			e.preventDefault();
			e.stopPropagation();
			const dragging = wrapper.find('.dragging');
			const target = $(this);

			// Only allow drop on same level
			if (dragging.data('level') === target.data('level') && !target.hasClass('dragging')) {
				// Insert before or after based on position
				const rect = this.getBoundingClientRect();
				const midY = rect.top + rect.height / 2;

				if (e.originalEvent.clientY < midY) {
					dragging.insertBefore(target);
				} else {
					// Check if there's a children container after target
					const nextEl = target.next();
					if (nextEl.hasClass('category-children')) {
						dragging.insertAfter(nextEl);
					} else {
						dragging.insertAfter(target);
					}
				}

				// Immediately update weightages after successful drop
				setTimeout(() => {
					update_weightages(wrapper);
				}, 50);
			}

			target.removeClass('drag-over');
		});
	});

	// Also handle weightage input changes
	wrapper.find('.item-weightage').on('change', function() {
		wrapper.find('.btn-save-order').prop('disabled', false);
	});

	// Handle individual toggle button clicks
	wrapper.find('.toggle-children').on('click', function(e) {
		e.stopPropagation();
		const toggle = $(this);
		const parent_item = toggle.closest('.category-tree-item');
		const parent_name = parent_item.data('name');
		const children_container = parent_item.next('.category-children');

		if (children_container.length) {
			children_container.toggleClass('collapsed');
			toggle.text(children_container.hasClass('collapsed') ? '▶' : '▼');
		}
	});
}

function update_weightages(wrapper) {
	// Update weightages based on new visual positions
	// Higher position (top of list) = higher weightage
	const containers = wrapper.find('.category-tree, .category-children');

	containers.each(function() {
		const container = $(this);
		// Get direct children items only (not nested)
		const items = container.children('.category-tree-item');
		const count = items.length;

		if (count === 0) return;

		items.each(function(index) {
			const $item = $(this);
			// Higher position (lower index) = higher weightage
			// Use larger increments for clearer ordering
			const newWeightage = (count - index) * 10;

			// Update both the input and data attribute
			$item.find('.item-weightage').val(newWeightage);
			$item.attr('data-weightage', newWeightage);
			$item.data('weightage', newWeightage);
		});
	});

	// Enable save button to indicate changes
	wrapper.find('.btn-save-order').prop('disabled', false);

	// Visual feedback that order was updated
	wrapper.find('.btn-save-order').addClass('btn-primary-dark');
	setTimeout(() => {
		wrapper.find('.btn-save-order').removeClass('btn-primary-dark');
	}, 300);
}

function save_category_order(wrapper) {
	const order_data = [];

	wrapper.find('.category-tree-item').each(function() {
		const item = $(this);
		order_data.push({
			name: item.data('name'),
			weightage: parseInt(item.find('.item-weightage').val()) || 0
		});
	});

	frappe.call({
		method: 'webshop.webshop.doctype.webshop_settings.webshop_settings.save_category_order',
		args: {
			order_data: JSON.stringify(order_data)
		},
		freeze: true,
		freeze_message: __('Saving category order...'),
		callback: function(r) {
			if (r.message && r.message.success) {
				frappe.show_alert({
					message: r.message.message,
					indicator: 'green'
				});
				wrapper.find('.btn-save-order').prop('disabled', true);
			}
		}
	});
}

//// Neoffice — the Emails tab: what the follow-ups and cart reminders did
//// lately, so switching them on is a decision made with the figures in view.
frappe.ui.form.on("Webshop Settings", {
	refresh(frm) {
		const note = frm.get_field("follow_up_note");
		if (note) {
			// An HTML field's options are not translated by the form, and anything
			// written straight into the wrapper is overwritten by the next
			// refresh_input(), which re-renders df.options. So replace the options.
			const link = (doctype, label) =>
				`<a href="/app/${frappe.router.slug(doctype)}">${label}</a>`;
			note.df.options =
				`<p>${__("Which purchase, how many days later, which template: {0}.", [link("Purchase Follow-up", __("Purchase Follow-up"))])} ` +
				`${__("Emails go out every morning at 08:15; what a customer received shows in the customer's timeline and in {0}.", [link("Purchase Follow-up Entry", __("Purchase Follow-up Entry"))])}</p>`;
			note.refresh_input();
		}
		//// Neoffice — the Assistant tab: shows the shop assistant's on/off status
		//// on refresh (91bddb9fa1 "feat(assistant): le socle de l'assistant de la boutique").
		fill_assistant_status(frm);
		const field = frm.get_field("follow_up_status");
		if (!field) return;
		frappe.call({
			method: "webshop.webshop.utils.follow_ups.get_email_stats",
			callback(r) {
				const d = r.message || {};
				// Each figure opens the list it was counted from.
				const row = (label, value, route) =>
					`<div class="d-flex justify-content-between py-1 border-bottom"><a class="text-muted" href="${route}">${label}</a><strong>${value}</strong></div>`;
				field.$wrapper.html(
					`<div style="max-width: 420px">` +
						row(__("Follow-ups enabled"), `${d.flows_enabled || 0} / ${d.flows_total || 0}`, "/app/purchase-follow-up") +
						row(__("Customers scheduled"), d.entries_scheduled || 0, "/app/purchase-follow-up-entry?status=Scheduled") +
						row(__("Due today"), d.entries_due || 0, "/app/purchase-follow-up-entry?status=Scheduled") +
						row(__("Follow-up emails sent, last 30 days"), d.follow_ups_sent_30d || 0, "/app/purchase-follow-up-entry") +
						row(__("Cart reminders sent, last 30 days"), d.reminders_sent_30d || 0, "/app/abandoned-cart-reminder") +
						row(__("Carts recovered, last 30 days"), d.reminders_converted_30d || 0, "/app/abandoned-cart-reminder?converted=1") +
						`</div>`
				);
			},
		});
	},
});


//// Neoffice — the Assistant tab: what the shop assistant did this month, and
//// what it cost, so the switch and the cap are decided with the figures in view.
function fill_assistant_status(frm) {
	const field = frm.get_field("assistant_status");
	if (!field) return;
	frappe.call({
		method: "webshop.webshop.assistant.api.usage_stats",
		callback(r) {
			const d = r.message || {};
			const row = (label, value, route) =>
				`<div class="d-flex justify-content-between py-1 border-bottom"><a class="text-muted" href="${route}">${label}</a><strong>${value}</strong></div>`;
			const cap = d.monthly_cap ? ` / ${d.monthly_cap}` : "";
			//// Neoffice — the counters of lot D of the 2026-10-30 audit: every request that reached the shop, the ones turned
			//// away included, and why. Counted on the server (a counter in the browser is a counter anyone can write).
			const reasons = {
				rate: __("Too many requests"),
				day_limit: __("Daily limit"),
				month_cap: __("Monthly cap"),
				outage: __("Model not answering"),
				busy: __("Too busy"),
				locked: __("Previous message still answered"),
				off: __("Assistant off"),
			};
			const refused = Object.keys(reasons)
				.filter((key) => (d.refused || {})[key])
				.map((key) => `${reasons[key]}: ${d.refused[key]}`)
				.join(" · ");
			const today = d.today || {};
			const feedback = d.feedback || {};
			//// Neoffice — the rows of lot D's counters, built apart so that this marker sits right above them
			const requests_html =
				row(__("Requests today"), `${today.received || 0} (${__("{0} answered, {1} turned away", [today.answered || 0, today.refused || 0])})`, "/app/query-report/Shop%20Assistant%20Usage") +
				row(__("Requests this month"), `${d.requests || 0} (${__("{0} answered, {1} turned away", [d.answered || 0, d.refused_total || 0])})`, "/app/query-report/Shop%20Assistant%20Usage") +
				(refused ? `<div class="text-muted small py-1">${frappe.utils.escape_html(refused)}</div>` : "") +
				row(
					__("Opinions of visitors"),
					//// Neoffice — one sentence to translate, its numbers as placeholders
					__("{0} useful · {1} not useful · {2} reported", [feedback.up || 0, feedback.down || 0, feedback.reported || 0]),
					"/app/query-report/Shop%20Assistant%20Unanswered%20Questions"
				);
			field.$wrapper.html(
				`<div style="max-width: 420px">` +
					//// Neoffice — lot D's figures come first
					requests_html +
					row(__("Conversations"), d.conversations || 0, "/app/shop-assistant-conversation") +
					row(__("Messages"), d.messages || 0, "/app/shop-assistant-conversation") +
					row(__("Tokens used"), `${(d.tokens || 0).toLocaleString()}${cap}`, "/app/shop-assistant-conversation") +
					row(__("Handed over to the team"), d.escalated || 0, "/app/shop-assistant-conversation?status=Escalated") +
					(d.estimated_cost != null ? row(__("Estimated cost"), format_currency(d.estimated_cost), "/app/shop-assistant-conversation") : "") +
					`</div>`
			);
		},
	});
}

//// Neoffice — the Store tab: the public holidays where the shop stands.
//// Typing them by hand means retyping them every year and getting the movable
//// ones wrong (Easter Monday, Ascension, Corpus Christi), half of which are
//// cantonal anyway. The canton list and the holidays both come from
//// openholidaysapi.org, so the picker is filled from the provider rather than
//// from 26 hard-coded options that would only ever suit Switzerland.
frappe.ui.form.on("Webshop Settings", {
	refresh(frm) {
		fill_store_holiday_help(frm);
		fill_store_holiday_regions(frm);
		frm.add_custom_button(__("Fetch public holidays"), () => fetch_store_holidays(frm), __("Store"));
	},

	store_holiday_country(frm) {
		//// The canton list belongs to the country: emptying the region avoids
		//// keeping a Valais code on a shop that just moved to France.
		frm.set_value("store_holiday_region", "");
		fill_store_holiday_regions(frm);
	},
});

function fill_store_holiday_regions(frm) {
	const field = frm.get_field("store_holiday_region");
	if (!field) return;
	const country = (frm.doc.store_holiday_country || "").trim();
	if (!country) {
		field.df.options = [""];
		field.refresh();
		return;
	}
	frappe.call({
		method: "webshop.webshop.utils.holidays.get_subdivisions",
		args: { country: country },
		callback(r) {
			const rows = (r && r.message) || [];
			//// The stored value is kept in the list even when the provider is
			//// unreachable, so a refresh never silently blanks a saved canton.
			const current = frm.doc.store_holiday_region;
			const options = [""].concat(rows.map((row) => row.value));
			if (current && !options.includes(current)) options.push(current);
			field.df.options = options;
			//// Show "Valais" rather than "CH-VS" in the dropdown.
			const labels = {};
			rows.forEach((row) => (labels[row.value] = `${row.label} (${row.value})`));
			field.df.get_label = (value) => labels[value] || value;
			field.refresh();
		},
	});
}

function fetch_store_holidays(frm) {
	if (!frm.doc.store_holiday_country) {
		frappe.msgprint(__("Choose the country of the store first."));
		return;
	}
	frappe.dom.freeze(__("Fetching the public holidays…"));
	frappe.call({
		method: "webshop.webshop.utils.holidays.refresh_store_holidays",
		callback(r) {
			frappe.dom.unfreeze();
			const out = (r && r.message) || {};
			if (!out.ok) return;
			frm.reload_doc();
			frappe.msgprint({
				title: __("Public holidays"),
				indicator: "green",
				message: __("{0} days fetched into {1}, for {2}.", [
					out.fetched,
					`<a href="/app/holiday-list/${encodeURIComponent(out.name)}">${frappe.utils.escape_html(out.name)}</a>`,
					(out.years || []).join(", "),
				]),
			});
		},
		error() {
			frappe.dom.unfreeze();
		},
	});
}

function fill_store_holiday_help(frm) {
	const help = frm.get_field("store_holidays_help");
	if (!help) return;
	//// An HTML field's options are not translated by the form and are re-rendered
	//// on every refresh, so the wrapper is not the place to write — replace options.
	help.df.options =
		`<p class="text-muted small">${__(
			"The shop closes automatically on the days of this list, on top of the exceptional closures above."
		)} ${__("Fetched from openholidaysapi.org; nothing is called while a visitor loads a page.")}</p>`;
	help.refresh_input();
}

//// Neoffice — the Google Shopping tab (#691 lot 3): write every site's feed now, instead of
//// waiting for the night, and read what went and what did not (seo/feeds/google.py). A worker
//// writes it — pricing as a visitor switches the user, which must never happen inside the
//// request of whoever pressed the button — and sends the report to that user when it is done.
const GOOGLE_FEED_DONE = "webshop_google_feed_done";

frappe.ui.form.on("Webshop Settings", {
	refresh(frm) {
		if (!frm.doc.enable_google_feed || frm.is_dirty()) return;
		frm.add_custom_button(
			__("Write the Google Shopping feed now"),
			() => {
				frappe.realtime.off(GOOGLE_FEED_DONE);
				frappe.realtime.on(GOOGLE_FEED_DONE, (report) => {
					frappe.realtime.off(GOOGLE_FEED_DONE);
					frm.reload_doc();
					frappe.msgprint({
						title: __("Google Shopping feed"),
						message: `<pre style="white-space: pre-wrap">${frappe.utils.escape_html(report || "")}</pre>`,
					});
				});
				frappe.call({
					method: "webshop.webshop.seo.feeds.google.generate_now",
					callback() {
						frappe.show_alert({message: __("Writing the feed…"), indicator: "blue"});
					},
					error() {
						frappe.realtime.off(GOOGLE_FEED_DONE);
					},
				});
			},
			__("Google Shopping")
		);
	},
});
