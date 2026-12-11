/*
 * Integration snippet for STM32CubeMX-generated USB_Device/App/usbd_cdc_if.c
 * and Core/Src/main.c (STM32G474RET6 Ford AI Tuning Suite VCI).
 */

#include "usbd_cdc_if.h"
#include "vci_fdcan.h"
#include "vci_mux.h"
#include <string.h>

extern USBD_HandleTypeDef hUsbDeviceFS;

/* Call once in main.c after MX_FDCAN1_Init(), MX_FDCAN2_Init(), and MX_USB_Device_Init():
 *   VCI_Mux_Init();
 *   VCI_FDCAN_Init(&hfdcan1, &hfdcan2);
 */

static int8_t CDC_Receive_FS_VCI(uint8_t *Buf, uint32_t *Len)
{
    uint32_t offset = 0U;

    if (Buf == NULL || Len == NULL) {
        return USBD_FAIL;
    }

    while (offset < *Len) {
        uint32_t remaining = *Len - offset;

        /* 1. Control command: [0xBB, cmd, arg] */
        if (Buf[offset] == VCI_CMD_PREFIX && remaining >= VCI_CMD_SIZE) {
            uint8_t cmd = Buf[offset + 1U];
            uint8_t arg = Buf[offset + 2U];

            if (cmd == VCI_CMD_SELECT_BUS) {
                VCI_Mux_SelectBus((VCI_BusChannel_t)arg);
            } else if (cmd == VCI_CMD_SET_FD_MODE) {
                VCI_FDCAN_SetFdMode(arg);
            }
            offset += VCI_CMD_SIZE;
            continue;
        }

        /* 2. Fixed 72-byte CAN / CAN-FD frame: [0xAA ... 0x55] */
        if (Buf[offset] == VCI_FRAME_SOF && remaining >= VCI_FRAME_SIZE) {
            const VCI_UsbCanFrame_t *frame = (const VCI_UsbCanFrame_t *)&Buf[offset];
            if (frame->eof == VCI_FRAME_EOF) {
                VCI_FDCAN_SendFrame(frame);
                offset += VCI_FRAME_SIZE;
                continue;
            }
        }

        /* Re-sync on next byte if misaligned */
        offset += 1U;
    }

    USBD_CDC_SetRxBuffer(&hUsbDeviceFS, &Buf[0]);
    USBD_CDC_ReceivePacket(&hUsbDeviceFS);
    return USBD_OK;
}

/* Forward HAL FDCAN RX FIFO0 interrupt callback to VCI driver */
void HAL_FDCAN_RxFifo0Callback(FDCAN_HandleTypeDef *hfdcan, uint32_t RxFifo0ITs)
{
    VCI_FDCAN_RxFifo0Callback(hfdcan, RxFifo0ITs);
}
