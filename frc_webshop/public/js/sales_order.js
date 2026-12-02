frappe.ui.form.on("Sales Order", {
  refresh(frm) {
    if (frm.doc.docstatus !== 1 || frm.doc.order_type !== "Shopping Cart") return;
    if (cint(frm.doc.per_picked) || cint(frm.doc.per_delivered)) return;
    if (!frm.perm || !frm.perm[0] || !frm.perm[0].write) return;
    if (frm.__frcSourceWarehouseButton) return;

    frappe.call({
      method: "frc_webshop.checkout.get_frc_source_warehouses",
      args: { company: frm.doc.company },
      callback: function (r) {
        const warehouses = Array.isArray(r.message) ? r.message : [];
        if (!warehouses.length) return;
        frm.__frcSourceWarehouseButton = true;
        frm.add_custom_button(__("Ganti Source Warehouse"), function () {
          open_source_warehouse_dialog(frm, warehouses);
        });
      },
    });
  },
});

function open_source_warehouse_dialog(frm, warehouses) {
  const options = [
    { value: "auto", label: __("Otomatis (stok tersedia)") },
  ].concat(warehouses.map(function (warehouse) {
    return { value: warehouse, label: warehouse };
  }));

  const dialog = new frappe.ui.Dialog({
    title: __("Ganti Source Warehouse"),
    fields: [
      {
        fieldname: "warehouse",
        fieldtype: "Select",
        label: __("Source Warehouse"),
        options: options,
        default: "auto",
        reqd: 1,
        description: __(
          "Otomatis memilih gudang FRC yang stoknya cukup. Pilihan manual harus punya stok untuk semua item."
        ),
      },
    ],
    primary_action_label: __("Simpan"),
    primary_action(values) {
      frappe.call({
        method: "frc_webshop.checkout.change_source_warehouse",
        args: {
          sales_order: frm.doc.name,
          source_warehouse: values.warehouse,
        },
        callback: function (r) {
          if (!r.exc) {
            dialog.hide();
            frm.reload_doc();
          }
        },
      });
    },
  });
  dialog.show();
}

