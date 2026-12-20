fn main(total: u64, units_per_pack: u64, packs_per_box: u64) -> pub (u64, u64, u64) {
    let packs = total / units_per_pack;
    let loose = total % units_per_pack;
    let boxes = packs / packs_per_box;
    let spare = packs % packs_per_box;
    (boxes, spare, loose)
}
