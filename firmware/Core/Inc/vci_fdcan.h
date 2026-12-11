#ifndef VCI_FDCAN_H
#define VCI_FDCAN_H

#ifdef __cplusplus
extern "C" {
#endif

#include "stm32g4xx_hal.h"
#include "vci_mux.h"
#include <stdint.h>

/* USB CDC Binary Protocol Constants (matching core/stm32_bus.py) */
#define VCI_FRAME_SOF           0xAAU
#define VCI_FRAME_EOF           0x55U
#define VCI_FRAME_SIZE          72U

#define VCI_CMD_PREFIX          0xBBU
#define VCI_CMD_SELECT_BUS      0x01U
#define VCI_CMD_SET_FD_MODE     0x02U
#define VCI_CMD_SIZE            3U

#define VCI_FLAG_EXTENDED_ID    (1U << 0)
#define VCI_FLAG_IS_FD          (1U << 1)
#define VCI_FLAG_BRS            (1U << 2)
#define VCI_FLAG_RTR            (1U << 3)
#define VCI_FLAG_ERROR          (1U << 4)

/* 72-byte packed USB CAN/CAN-FD frame (<BBIB64sB in Python struct) */
typedef struct __attribute__((packed)) {
    uint8_t  sof;       /* 0xAA */
    uint8_t  flags;     /* VCI_FLAG_* */
    uint32_t can_id;    /* Little-endian 11-bit or 29-bit ID */
    uint8_t  dlc;       /* Payload length in bytes (0..64) */
    uint8_t  data[64];  /* Zero-padded payload */
    uint8_t  eof;       /* 0x55 */
} VCI_UsbCanFrame_t;

HAL_StatusTypeDef VCI_FDCAN_Init(FDCAN_HandleTypeDef *hfdcan1, FDCAN_HandleTypeDef *hfdcan2);
HAL_StatusTypeDef VCI_FDCAN_SetFdMode(uint8_t enable_fd);
HAL_StatusTypeDef VCI_FDCAN_SendFrame(const VCI_UsbCanFrame_t *frame);
void VCI_FDCAN_RxFifo0Callback(FDCAN_HandleTypeDef *hfdcan, uint32_t RxFifo0ITs);

uint8_t  VCI_FDCAN_DlcToBytes(uint32_t hal_dlc);
uint32_t VCI_FDCAN_BytesToDlc(uint8_t len);

#ifdef __cplusplus
}
#endif

#endif /* VCI_FDCAN_H */
