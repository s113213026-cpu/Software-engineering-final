const inventory = document.querySelector(".booking-items");
const note = document.querySelector("#stock-note");
const slots = ["date", "start", "end"].map(key => document.querySelector("#booking-" + key));
const equipment = inventory.querySelectorAll("select");
let revision = 0;

async function updateStock() {
    const current = ++revision;
    const [date, start, end] = slots.map(input => input.value);
    for (const field of equipment) {
        field.onchange = null;
        field.setCustomValidity("");
        for (const option of field.options) option.disabled = false;
        field.nextElementSibling.textContent = "總數 " + (field.options.length - 1);
    }
    if (!date || !start || !end || start >= end) {
        note.textContent = "請選擇日期，並確認結束時間晚於開始時間。";
        return;
    }
    note.textContent = "查詢庫存中…";
    try {
        const response = await fetch(inventory.dataset.stock + "?" + new URLSearchParams({date, start, end}));
        if (!response.ok) throw new Error();
        const stock = await response.json();
        if (current !== revision) return;
        for (const field of equipment) {
            const left = stock[field.dataset.item];
            field.nextElementSibling.textContent = "可借 " + left + " / " + (field.options.length - 1);
            for (const option of field.options) option.disabled = !option.selected && Number(option.value) > left;
            field.setCustomValidity(Number(field.value) > left ? "庫存不足，請減少借用數量。" : "");
            field.onchange = () => {
                for (const option of field.options) option.disabled = Number(option.value) > left;
                field.setCustomValidity("");
            };
        }
        note.textContent = "各教室共用設備。送出後即保留，退件或歸還後釋出。";
    } catch {
        if (current === revision) note.textContent = "目前無法查詢，送出時會再次確認庫存。";
    }
}
slots.forEach(input => input.addEventListener("change", updateStock));
if (slots.every(input => input.value)) updateStock();
