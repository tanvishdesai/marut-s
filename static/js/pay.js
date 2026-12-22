const button = document.getElementById("pay");
button.addEventListener("click", () => {
  if (!window.Razorpay) {
    document.getElementById("pay-error").hidden = false;
    return;
  }
  const form = document.getElementById("paid");
  new Razorpay({
    key: button.dataset.key,
    order_id: button.dataset.order,
    amount: button.dataset.amount,
    currency: "INR",
    name: button.dataset.store,
    prefill: { name: button.dataset.name, email: button.dataset.email, contact: button.dataset.phone },
    handler(response) {
      for (const [name, value] of Object.entries(response)) {
        if (form.elements[name]) form.elements[name].value = value;
      }
      form.submit();
    },
  }).open();
});
